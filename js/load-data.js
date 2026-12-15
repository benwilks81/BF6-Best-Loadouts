// Loads the data files that the daily refresh rewrites, with a stamp that
// changes every 10 minutes. Caches in front of the site (Railway, GitHub
// Pages) keep files by their full address, and the files themselves never
// change name, so without the stamp a cache could keep serving an old copy
// for hours. With it, no copy can be more than 10 minutes old.
// document.write keeps the scripts loading in order, before the page scripts
// that read window.BF6_DATA.
(function () {
  var stamp = Math.floor(Date.now() / 600000).toString(36);
  var files = document.currentScript.getAttribute("data-files").split(" ");
  document.write(
    files
      .map(function (f) {
        return '<script src="./js/' + f + "?v=" + stamp + '"><\/script>';
      })
      .join("")
  );
})();
