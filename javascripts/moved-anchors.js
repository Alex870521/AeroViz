/* Sections that moved to another page keep their old links working.
 *
 * A link to a heading is resolved in the browser, so a redirect on the server
 * cannot follow it. When a page opens with a fragment listed here, go to where
 * that section lives now.
 */
(function () {
  const MOVED = {
    'guide/rawdatareader/': {
      'quality-control': 'guide/reader-qc/',
      'qc-report': 'guide/reader-qc/#qc-report',
      'qc-from-a-configuration-file': 'guide/reader-qc/#qc-from-a-configuration-file',
      'write-a-qc-report': 'guide/reader-qc/#write-a-qc-report',
      'output-files': 'guide/reader-outputs/#output-files',
      'export-to-netcdf': 'guide/reader-outputs/#export-to-netcdf',
      'inventory-a-folder-before-reading': 'guide/reader-outputs/#inventory-a-folder-before-reading',
      'force-re-read': 'guide/reader-outputs/#force-re-read',
      'incremental-re-read-per-file-parse-cache': 'guide/reader-outputs/#incremental-re-read-per-file-parse-cache',
      'common-issues': 'guide/reader-troubleshooting/',
      'filenotfounderror-no-files-in-could-be-read': 'guide/reader-troubleshooting/#filenotfounderror-no-files-in-could-be-read',
      'valueerror-all-files-were-either-empty-or-failed-to-read': 'guide/reader-troubleshooting/#valueerror-all-files-were-either-empty-or-failed-to-read',
      'keyerror-instrument-name-is-not-valid': 'guide/reader-troubleshooting/#keyerror-instrument-name-is-not-valid',
      'size_range-raised-an-error': 'guide/reader-troubleshooting/#size_range-raised-an-error',
      'my-smps-aps-frame-has-no-total_num-or-other-statistic-columns': 'guide/reader-troubleshooting/#my-smps-aps-frame-has-no-total_num-or-other-statistic-columns',
      'the-frame-is-huge-and-mostly-nan': 'guide/reader-troubleshooting/#the-frame-is-huge-and-mostly-nan',
      'insufficient-memory': 'guide/reader-troubleshooting/#insufficient-memory',
    },
  };

  function follow() {
    const fragment = decodeURIComponent(location.hash.slice(1));
    if (!fragment || document.getElementById(fragment)) return;
    for (const [page, sections] of Object.entries(MOVED)) {
      if (!location.pathname.endsWith('/' + page) || !Object.hasOwn(sections, fragment)) continue;
      const root = location.pathname.slice(0, location.pathname.length - page.length);
      // Only ever to a path on this site. A crafted address such as
      // `//other.example/guide/rawdatareader/#...` reaches this script through
      // the 404 page, and `//other.example/...` would be read as another host.
      if (!root.startsWith('/') || root.startsWith('//') || root.includes('\\')) return;
      const target = new URL(root + sections[fragment], location.origin);
      if (target.origin !== location.origin) return;
      location.replace(target.href);
      return;
    }
  }

  if (window.document$) window.document$.subscribe(follow);
  else follow();
})();
