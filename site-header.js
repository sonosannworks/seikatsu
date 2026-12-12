/* ===== サポートナビ共通ヘッダー =====
   使い方：<header id="site-header" class="sn-header"></header> の直後で
   <script src="site-header.js"></script> を読み込みます（defer は付けない）。
   - ページ内にほかの h1 があるときは data-title-tag="p" を付けると、サイト名を p で出します。
   - 「トップに戻る」は index.html へのリンクです。そのページで window.onSiteTop が
     定義されていれば、移動せずにその関数を呼びます（index.html で最初の画面に戻す処理）。 */
(function () {
  var header = document.getElementById('site-header');
  if (!header) return;
  var tag = header.getAttribute('data-title-tag') === 'p' ? 'p' : 'h1';
  var NEWTAB = '<span class="sr-only">（別のタブで開きます）</span>';

  header.innerHTML =
    '<div class="sn-bar">' +
      '<' + tag + ' class="sn-title"><i class="fas fa-hands-helping sn-title-icon" aria-hidden="true"></i>サポートナビ小林市<span class="demo-badge">（デモ版）</span></' + tag + '>' +
      '<button id="menu-btn" class="sn-menu-btn" type="button" aria-label="メニューを開く" aria-expanded="false" aria-controls="site-menu"><i class="fas fa-bars" aria-hidden="true"></i></button>' +
      '<nav id="site-menu" class="sn-menu" aria-label="サイトメニュー" hidden>' +
        '<a class="sn-item" href="index.html" data-sn-top><i class="fas fa-home" aria-hidden="true"></i>トップに戻る</a>' +
        '<a class="sn-item" href="https://sonosann-webai.net/kobayashi-bot.html" target="_blank" rel="noopener"><i class="fas fa-comments" aria-hidden="true"></i>介護・医療・福祉の案内ボット' + NEWTAB + '</a>' +
        '<hr class="sn-sep">' +
        '<a class="sn-item sn-sub" href="https://sonosann-webai.net/" target="_blank" rel="noopener"><i class="fas fa-info-circle" aria-hidden="true"></i>このサイトについて（運営：sonosann Web&amp;AIサポート）' + NEWTAB + '</a>' +
      '</nav>' +
    '</div>' +
    '<div class="sn-note">ケアマネジャー様・ご家族様向け：保険外サービス・介護保険サービスの検索ツール</div>';

  var btn = document.getElementById('menu-btn');
  var menu = document.getElementById('site-menu');

  function setOpen(open) {
    menu.hidden = !open;
    btn.setAttribute('aria-expanded', open ? 'true' : 'false');
    btn.setAttribute('aria-label', open ? 'メニューを閉じる' : 'メニューを開く');
  }

  btn.addEventListener('click', function () { setOpen(menu.hidden); });

  menu.addEventListener('click', function (e) {
    var link = e.target.closest('a');
    if (!link) return;
    setOpen(false);
    if (link.hasAttribute('data-sn-top') && typeof window.onSiteTop === 'function') {
      e.preventDefault();
      window.onSiteTop();
    }
  });

  // メニューの外を押したら閉じる
  document.addEventListener('click', function (e) {
    if (menu.hidden) return;
    if (!menu.contains(e.target) && !btn.contains(e.target)) setOpen(false);
  });

  // Esc で閉じて、ボタンにフォーカスを戻す
  document.addEventListener('keydown', function (e) {
    if (e.key !== 'Escape' || menu.hidden) return;
    setOpen(false);
    btn.focus();
  });
})();
