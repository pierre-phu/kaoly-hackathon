// Navigation discrète entre les pages de la démo, dans l'ordre du parcours.
// Chaque page l'inclut avec <script src="/nav.js" defer></script> :
// - une page à bandeau met <span id="demo-nav"></span> à l'endroit voulu ;
// - sinon (écran du technicien), une ligne grise est ajoutée en bas de <main>.
(function () {
  var PAGES = [
    ['/qr', 'signaler une panne'],
    ['/', 'fil en direct'],
    ['/tech', 'technicien'],
    ['/ceo', 'direction'],
    ['/replay', 'journées rejouées'],
  ];
  var path = location.pathname.replace(/\/+$/, '') || '/';
  var here = function (p) { return p === '/' ? path === '/' : path === p || path.indexOf(p + '/') === 0; };

  var css = document.createElement('style');
  css.textContent =
    '.demo-nav a{color:inherit;opacity:.7;text-decoration:none}.demo-nav a:hover{opacity:1;text-decoration:underline}' +
    '.demo-nav b{font-weight:600;color:inherit}.demo-nav a,.demo-nav b{white-space:nowrap}.demo-nav .sep{opacity:.45}' +
    '.demo-nav.foot{display:block;text-align:center;font-size:13px;color:#64748b;margin:24px 0 8px}';
  document.head.appendChild(css);

  var html = PAGES.map(function (p) {
    return here(p[0]) ? '<b aria-current="page">' + p[1] + '</b>' : '<a href="' + p[0] + '">' + p[1] + '</a>';
  }).join(' <span class="sep">·</span> ');  // espaces : la ligne peut se couper entre deux liens

  var slot = document.getElementById('demo-nav');
  if (slot) {
    slot.className = 'demo-nav';
    slot.innerHTML = html;
    return;
  }
  var main = document.querySelector('main');
  if (!main) return;
  var foot = document.createElement('nav');
  foot.className = 'demo-nav foot';
  foot.setAttribute('aria-label', 'Pages de la démo');
  foot.innerHTML = html;
  // main#app est réécrit à chaque écran du technicien : la ligne est remise en bas après chaque rendu
  var put = function () {
    main.querySelectorAll('.demo-nav.foot').forEach(function (n) { if (n !== foot) n.remove(); });  // copie recopiée par innerHTML +=
    if (foot.parentNode !== main || main.lastChild !== foot) main.appendChild(foot);
  };
  put();
  new MutationObserver(put).observe(main, { childList: true });
})();
