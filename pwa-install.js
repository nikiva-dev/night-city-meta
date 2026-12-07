/* Night City Meta: service worker registration, update pill, and Add to Home Screen.
   Uses the site's own CSS variables, so it follows the light/dark theme toggle. */
(function () {
  'use strict';

  var isStandalone = window.matchMedia('(display-mode: standalone)').matches ||
    window.matchMedia('(display-mode: fullscreen)').matches || navigator.standalone === true;

  injectSharedCss();
  syncThemeColorSetup();
  registerServiceWorker();
  if (!isStandalone) setupInstallPill();

  function injectSharedCss() {
    var css = '' +
      '.ncm-install,.ncm-update{position:fixed;z-index:1000;right:calc(16px + env(safe-area-inset-right,0px));bottom:calc(16px + env(safe-area-inset-bottom,0px));' +
      'display:none;align-items:stretch;background:var(--surface,#fff);color:var(--ink,#121417);border:1px solid var(--rule-strong,#D0D5DD);' +
      'border-radius:999px;box-shadow:0 6px 20px rgba(0,0,0,.22);font:600 14px/1 var(--body,system-ui,-apple-system,"Segoe UI",sans-serif);overflow:hidden}' +
      '.ncm-install.is-visible,.ncm-update.is-visible{display:flex;animation:ncm-in .22s ease-out}' +
      '@keyframes ncm-in{from{opacity:0;transform:translateY(8px)}to{opacity:1;transform:none}}' +
      '@media (prefers-reduced-motion:reduce){.ncm-install.is-visible,.ncm-update.is-visible{animation:none}}' +
      // Phones: the Color/Legends switch floats in the same corner, so sit above it.
      '@media (max-width:900px){.ncm-install,.ncm-update{right:max(12px,env(safe-area-inset-right,0px));bottom:calc(max(12px,env(safe-area-inset-bottom,0px)) + 64px)}}' +
      '.ncm-install button,.ncm-update button{all:unset;cursor:pointer;display:inline-flex;align-items:center;gap:8px;box-sizing:border-box}' +
      '.ncm-install .ncm-go,.ncm-update .ncm-go{padding:12px 16px;min-height:44px}' +
      '.ncm-install .ncm-x{padding:0 14px 0 8px;min-width:44px;justify-content:center;color:var(--ink-3,#5C6570);font-size:18px}' +
      '.ncm-install button:focus-visible,.ncm-update button:focus-visible{outline:2px solid var(--accent,#1F4B99);outline-offset:-3px;border-radius:999px}' +
      '.ncm-install svg,.ncm-update svg{flex:none;color:var(--accent,#1F4B99)}' +
      '.ncm-update{z-index:1002}' +
      '.ncm-sheet{position:fixed;inset:0;z-index:1001;display:none;align-items:flex-end;justify-content:center;background:rgba(0,0,0,.5)}' +
      '.ncm-sheet.is-open{display:flex}' +
      '.ncm-card{width:min(100%,460px);box-sizing:border-box;background:var(--surface,#fff);color:var(--ink,#121417);border:1px solid var(--rule-strong,#D0D5DD);' +
      'border-radius:18px 18px 0 0;padding:20px 20px calc(24px + env(safe-area-inset-bottom,0px));font:15px/1.45 var(--body,system-ui,-apple-system,"Segoe UI",sans-serif)}' +
      '.ncm-head{display:flex;align-items:center;gap:14px;margin-bottom:16px}' +
      '.ncm-head img{width:56px;height:56px;border-radius:13px}' +
      '.ncm-head h2{margin:0;font-size:18px;line-height:1.2}' +
      '.ncm-head p{margin:2px 0 0;color:var(--ink-3,#5C6570);font-size:13px}' +
      '.ncm-card ol{margin:0 0 18px;padding-left:22px}.ncm-card li{margin:8px 0}' +
      '.ncm-card li svg{vertical-align:-4px;color:var(--accent,#1F4B99)}' +
      '.ncm-close{all:unset;cursor:pointer;display:block;width:100%;box-sizing:border-box;text-align:center;padding:13px;border-radius:10px;' +
      'background:var(--accent,#1F4B99);color:var(--chart-bar-text,#fff);font-weight:600}' +
      '.ncm-close:focus-visible{outline:2px solid var(--ink,#121417);outline-offset:2px}';
    var style = document.createElement('style');
    style.textContent = css;
    document.head.appendChild(style);
  }

  function syncThemeColorSetup() {
    function syncThemeColor() {
      var meta = document.querySelector('meta[name="theme-color"]:not([media])');
      if (!meta) {
        meta = document.createElement('meta');
        meta.name = 'theme-color';
        document.head.appendChild(meta);
      }
      var bg = getComputedStyle(document.body).backgroundColor;
      if (bg && bg !== 'rgba(0, 0, 0, 0)') meta.content = bg;
    }
    new MutationObserver(syncThemeColor).observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme'],
    });
    document.addEventListener('DOMContentLoaded', syncThemeColor);
  }

  function registerServiceWorker() {
    if (!('serviceWorker' in navigator)) return;
    if (location.protocol !== 'https:' && location.hostname !== 'localhost') return;

    var refreshing = false;
    navigator.serviceWorker.addEventListener('controllerchange', function () {
      if (!refreshing) return;
      refreshing = false;
      location.reload();
    });

    window.addEventListener('load', function () {
      navigator.serviceWorker.register('sw.js', { scope: './' }).then(function (reg) {
        watchForUpdate(reg, function () {
          refreshing = true;
        });
        try {
          reg.update();
        } catch (e) {}
      }).catch(function () {});
    });
  }

  function watchForUpdate(reg, markRefreshing) {
    function offerRefresh() {
      showUpdatePill(function () {
        markRefreshing();
        if (reg.waiting) {
          reg.waiting.postMessage({ type: 'SKIP_WAITING' });
        } else {
          location.reload();
        }
      });
    }

    if (reg.waiting && navigator.serviceWorker.controller) offerRefresh();

    reg.addEventListener('updatefound', function () {
      var worker = reg.installing;
      if (!worker) return;
      worker.addEventListener('statechange', function () {
        if (worker.state === 'installed' && navigator.serviceWorker.controller) {
          offerRefresh();
        }
      });
    });
  }

  function showUpdatePill(onTap) {
    var existing = document.querySelector('.ncm-update');
    if (existing) {
      existing.classList.add('is-visible');
      return;
    }
    var refreshIcon = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.6-6.2"/><path d="M21 3v7h-7"/></svg>';
    var pill = document.createElement('div');
    pill.className = 'ncm-update';
    pill.setAttribute('role', 'status');
    pill.innerHTML = '<button type="button" class="ncm-go">' + refreshIcon +
      '<span>New version — tap to refresh</span></button>';
    pill.querySelector('.ncm-go').addEventListener('click', onTap);
    document.body.appendChild(pill);
    pill.classList.add('is-visible');
    var install = document.querySelector('.ncm-install');
    if (install) install.classList.remove('is-visible');
  }

  function setupInstallPill() {
    var DISMISS_KEY = 'ncm-install-dismissed';
    var DISMISS_DAYS = 14;
    function dismissedRecently() {
      try {
        var t = Number(localStorage.getItem(DISMISS_KEY));
        return t && Date.now() - t < DISMISS_DAYS * 864e5;
      } catch (e) {
        return false;
      }
    }

    var ua = navigator.userAgent;
    var isIOS = /iPhone|iPad|iPod/.test(ua) ||
      (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    var deferredPrompt = null;
    var btn, sheet;

    var addIcon = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M12 8v6M9 11h6"/></svg>';
    var shareIcon = '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 15V3M8 7l4-4 4 4"/><path d="M6 11H5a1 1 0 0 0-1 1v8a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-8a1 1 0 0 0-1-1h-1"/></svg>';

    function build() {
      btn = document.createElement('div');
      btn.className = 'ncm-install';
      btn.innerHTML = '<button type="button" class="ncm-go">' + addIcon +
        '<span>Add to Home Screen</span></button>' +
        '<button type="button" class="ncm-x" aria-label="Hide for now">&times;</button>';
      btn.querySelector('.ncm-go').addEventListener('click', onInstallClick);
      btn.querySelector('.ncm-x').addEventListener('click', function () {
        try {
          localStorage.setItem(DISMISS_KEY, String(Date.now()));
        } catch (e) {}
        hide();
      });
      document.body.appendChild(btn);
    }
    function show() {
      if (document.querySelector('.ncm-update.is-visible')) return;
      if (!dismissedRecently()) {
        if (!btn) build();
        btn.classList.add('is-visible');
      }
    }
    function hide() {
      if (btn) btn.classList.remove('is-visible');
    }

    function onInstallClick() {
      if (deferredPrompt) {
        var p = deferredPrompt;
        deferredPrompt = null;
        p.prompt();
        p.userChoice.then(function (c) {
          if (c.outcome === 'accepted') hide();
          else show();
        });
        hide();
      } else if (isIOS) {
        openSheet();
      }
    }

    function openSheet() {
      if (!sheet) {
        sheet = document.createElement('div');
        sheet.className = 'ncm-sheet';
        sheet.setAttribute('role', 'dialog');
        sheet.setAttribute('aria-modal', 'true');
        sheet.setAttribute('aria-labelledby', 'ncm-sheet-title');
        sheet.innerHTML = '<div class="ncm-card">' +
          '<div class="ncm-head"><img src="icons/apple-touch-icon.png" alt=""><div>' +
          '<h2 id="ncm-sheet-title">Night City Meta</h2>' +
          '<p>Opens full-screen, works offline</p></div></div>' +
          '<ol><li>Tap the Share button ' + shareIcon + ' in the browser toolbar.</li>' +
          '<li>Scroll down and tap <strong>Add to Home Screen</strong>.</li>' +
          '<li>Tap <strong>Add</strong>.</li></ol>' +
          '<button type="button" class="ncm-close">Got it</button></div>';
        sheet.addEventListener('click', function (e) {
          if (e.target === sheet) closeSheet();
        });
        sheet.querySelector('.ncm-close').addEventListener('click', closeSheet);
        document.addEventListener('keydown', function (e) {
          if (e.key === 'Escape') closeSheet();
        });
        document.body.appendChild(sheet);
      }
      sheet.classList.add('is-open');
      sheet.querySelector('.ncm-close').focus();
    }
    function closeSheet() {
      if (sheet) sheet.classList.remove('is-open');
    }

    window.addEventListener('beforeinstallprompt', function (e) {
      e.preventDefault();
      deferredPrompt = e;
      show();
    });
    window.addEventListener('appinstalled', function () {
      deferredPrompt = null;
      hide();
    });

    if (isIOS) {
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', show);
      else show();
    }
  }
})();
