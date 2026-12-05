"""`AeroViz.tools`: the demo loaders, `group_stats`, and the two deprecated names."""
import numpy as np
import pandas as pd
import pytest

from AeroViz import DataBase, DataClassifier, group_stats, load_demo, load_demo_psd


@pytest.fixture(scope='module')
def demo():
    return load_demo()


def _hourly(start, periods, **columns):
    return pd.DataFrame(columns, index=pd.date_range(start, periods=periods, freq='h'))


# ---- loaders ----------------------------------------------------------------

def test_load_demo_is_a_time_indexed_frame(demo, capsys):
    assert isinstance(demo.index, pd.DatetimeIndex)
    assert len(demo) == 1416
    assert {'PM2.5', 'Extinction', 'WS'} <= set(demo.columns)
    load_demo()
    assert capsys.readouterr().out == ''  # a loader has nothing to announce


def test_load_demo_psd_matches_the_demo_period(demo):
    psd = load_demo_psd()
    assert psd.index.equals(demo.index)
    assert psd.columns.astype(float).is_monotonic_increasing


def test_database_still_works_and_says_what_to_use(demo, tmp_path):
    with pytest.warns(DeprecationWarning, match=r'load_demo\(\)'):
        pd.testing.assert_frame_equal(DataBase(load_data=True), demo)
    with pytest.warns(DeprecationWarning, match=r'load_demo_psd\(\)'):
        pd.testing.assert_frame_equal(DataBase(load_PSD=True), load_demo_psd())

    path = tmp_path / 'mine.csv'
    demo.iloc[:5, :3].to_csv(path)
    with pytest.warns(DeprecationWarning, match='read_csv'):
        assert DataBase(path).shape == (5, 3)


def test_database_names_the_file_it_cannot_find(tmp_path):
    missing = tmp_path / 'nowhere.csv'
    with pytest.warns(DeprecationWarning), pytest.raises(FileNotFoundError, match='nowhere.csv'):
        DataBase(missing)


@pytest.mark.parametrize('kwargs', [{}, {'load_data': True, 'load_PSD': True}])
def test_database_without_a_single_choice_is_an_error(kwargs):
    with pytest.raises(ValueError, match='file path'):
        DataBase(**kwargs)


# ---- group_stats ------------------------------------------------------------

def test_group_by_a_column_with_bin_edges_given_as_a_list(demo):
    before = demo.copy()
    mean, std = group_stats(demo, 'WS', bins=[0, 2, 4, 6, 10])

    assert list(mean.index) == [1.0, 3.0, 5.0, 8.0, 'Total']  # the middle of each bin
    assert mean.index.equals(std.index)
    in_first_bin = demo[(demo.WS > 0) & (demo.WS <= 2)]
    assert mean.loc[1.0, 'PM2.5'] == pytest.approx(in_first_bin['PM2.5'].mean())
    assert mean.loc['Total', 'PM2.5'] == pytest.approx(demo['PM2.5'].mean())
    pd.testing.assert_frame_equal(demo, before)  # the caller's frame is left alone


def test_quantile_groups_take_the_labels_given(demo):
    before_columns = list(demo.columns)
    mean, _ = group_stats(demo, 'PM2.5', quantiles=4, labels=['Q1', 'Q2', 'Q3', 'Q4'])
    assert list(mean.index) == ['Q1', 'Q2', 'Q3', 'Q4', 'Total']
    assert mean['PM2.5'].iloc[:4].is_monotonic_increasing
    assert list(demo.columns) == before_columns


def test_bins_and_quantiles_together_is_an_error(demo):
    with pytest.raises(ValueError, match='not both'):
        group_stats(demo, 'WS', bins=[0, 2, 4], quantiles=4)


def test_state_follows_the_two_quantiles_and_skips_missing_rows():
    values = np.arange(1.0, 11.0)
    df = _hourly('2021-01-01', 12, Extinction=[*values, np.nan, np.nan], x=1.0)
    df.loc[df.index[-1], 'x'] = 1000.0  # a row with no Extinction: belongs to no state

    mean, _ = group_stats(df, 'State')

    low, high = np.quantile(values, 0.2), np.quantile(values, 0.8)
    assert mean.loc['Clean', 'Extinction'] == pytest.approx(values[values < low].mean())
    assert mean.loc['Event', 'Extinction'] == pytest.approx(values[values >= high].mean())
    assert mean.loc['Transition', 'Extinction'] == pytest.approx(values[(values >= low) & (values < high)].mean())
    assert mean.loc[['Clean', 'Transition', 'Event'], 'x'].eq(1.0).all()
    assert mean.loc['Total', 'x'] > 1.0  # but it is still part of the total


def test_state_column_and_bounds_can_be_chosen():
    df = _hourly('2021-01-01', 10, PM=np.arange(1.0, 11.0))
    mean, _ = group_stats(df, 'State', state_column='PM', state_bounds=(0.5, 0.5))
    assert set(mean.index) == {'Clean', 'Event', 'Total'}
    assert mean.loc['Clean', 'PM'] == pytest.approx(3.0)
    assert mean.loc['Event', 'PM'] == pytest.approx(8.0)


def test_state_without_its_column_says_which_column():
    df = _hourly('2021-01-01', 5, PM=1.0)
    with pytest.raises(KeyError, match="'Extinction'.*state_column="):
        group_stats(df, 'State')


def test_bad_state_bounds_are_refused():
    df = _hourly('2021-01-01', 5, Extinction=1.0)
    with pytest.raises(ValueError, match='state_bounds'):
        group_stats(df, 'State', state_bounds=(0.8, 0.2))


def test_season_goes_by_month_in_any_year():
    index = pd.to_datetime(['2019-01-15', '2023-04-15', '2024-07-15', '2025-10-15', '2025-12-15'])
    df = pd.DataFrame({'x': [1.0, 2.0, 3.0, 4.0, 5.0]}, index=index)
    mean, _ = group_stats(df, 'Season')
    assert list(mean.index) == ['DJF', 'MAM', 'JJA', 'SON', 'Total']
    assert mean['x'].tolist() == [3.0, 2.0, 3.0, 4.0, 3.0]


def test_season_lists_only_the_seasons_present(demo):
    mean, _ = group_stats(demo, 'Season')
    assert list(mean.index) == ['DJF', 'MAM', 'Total']


def test_custom_seasons_include_both_ends_and_drop_the_rest():
    df = _hourly('2021-01-01', 72, x=np.arange(72.0))
    seasons = {'A': ('2021-01-01', '2021-01-01 23:00'), 'B': ('2021-01-02', '2021-01-02 23:00')}
    mean, _ = group_stats(df, 'Season', seasons=seasons)
    assert list(mean.index) == ['A', 'B', 'Total']
    assert mean['x'].tolist() == [11.5, 35.5, 35.5]


def test_season_state_uses_each_seasons_own_quantiles():
    # Two seasons a factor of 100 apart: with one pair of bounds for the whole
    # record every low-season hour would be Clean and every high-season hour
    # Event. Each season has to supply its own three states.
    low = _hourly('2021-01-01', 10, Extinction=np.arange(1.0, 11.0))
    high = _hourly('2021-07-01', 10, Extinction=np.arange(100.0, 1100.0, 100.0))
    df = pd.concat([low, high])

    mean, _ = group_stats(df, 'Season_State')

    clean = [1.0, 2.0, 100.0, 200.0]
    event = [9.0, 10.0, 900.0, 1000.0]
    assert mean.loc['Clean', 'Extinction'] == pytest.approx(np.mean(clean))
    assert mean.loc['Event', 'Extinction'] == pytest.approx(np.mean(event))


def test_hour_and_diurnal():
    df = _hourly('2021-01-01', 48, x=np.tile(np.arange(24.0), 2))
    mean, _ = group_stats(df, 'Hour')
    assert mean['x'].iloc[:24].tolist() == list(np.arange(24.0))
    mean, _ = group_stats(df, 'Diurnal')
    assert mean.loc['Day', 'x'] == pytest.approx(np.arange(7, 19).mean())
    assert mean.loc['Night', 'x'] == pytest.approx(np.r_[0:7, 19:24].mean())


def test_support_supplies_what_df_lacks(demo):
    mean, _ = group_stats(demo[['AS', 'AN']], 'State', support=demo)
    assert list(mean.columns) == ['AS', 'AN']
    assert list(mean.index) == ['Clean', 'Event', 'Transition', 'Total']

    by_wind, _ = group_stats(demo[['AS']], 'WS', support=demo, bins=[0, 2, 4])
    assert by_wind.loc[1.0, 'AS'] == pytest.approx(demo.loc[(demo.WS > 0) & (demo.WS <= 2), 'AS'].mean())


def test_a_column_of_the_same_name_wins_over_the_built_in():
    df = _hourly('2021-01-01', 4, Season=['wet', 'wet', 'dry', 'dry'], x=[1.0, 3.0, 5.0, 7.0])
    mean, _ = group_stats(df, 'Season')
    assert mean['x'].to_dict() == {'dry': 6.0, 'wet': 2.0, 'Total': 4.0}


def test_unknown_grouping_lists_the_built_ins(demo):
    with pytest.raises(KeyError, match='Season_State'):
        group_stats(demo, 'Nonexistent')


def test_time_groupings_need_a_time_index():
    df = pd.DataFrame({'x': [1.0, 2.0]})
    with pytest.raises(TypeError, match='DatetimeIndex'):
        group_stats(df, 'Hour')


# ---- the deprecated name ----------------------------------------------------

def test_dataclassifier_forwards_and_keeps_its_old_seasons(demo):
    cols = ['AS', 'AN']
    with pytest.warns(DeprecationWarning, match='group_stats'):
        mean, std = DataClassifier(demo[cols], by='State', df_support=demo)
    expected_mean, expected_std = group_stats(demo[cols], 'State', support=demo)
    pd.testing.assert_frame_equal(mean, expected_mean)
    pd.testing.assert_frame_equal(std, expected_std)

    with pytest.warns(DeprecationWarning):
        season, _ = DataClassifier(demo[cols], by='Season', df_support=demo)
    assert list(season.index) == ['2020-Summer', '2020-Autumn', '2020-Winter', '2021-Spring', 'Total']
    winter = demo.loc[:'2021-03-25 23:00', 'AS'].mean()
    assert season.loc['2020-Winter', 'AS'] == pytest.approx(winter)

    with pytest.warns(DeprecationWarning):
        cut, _ = DataClassifier(demo, by='WS', cut_bins=[0, 2, 4, 6, 10])
    assert list(cut.index) == [1.0, 3.0, 5.0, 8.0, 'Total']
