/* Лише для показу верстки. Бекенд замінює цей файл:
   після підключення порту ставить атрибути на <html> за даними з S3
   (див. README.md, розділ «Стан сторінки»). */
(function () {
  var root = document.documentElement;
  var STATES = {
    none: { connection: 'none' },
    mvp: { connection: 'connected', vehicle: 'crossover', ble: true, sd: true },
    truck: { connection: 'connected', vehicle: 'truck', trailer: true, ble: true, lte: true, sd: true }
  };

  function read(key) { try { return localStorage.getItem(key); } catch (e) { return null; } }
  function write(key, val) { try { localStorage.setItem(key, val); } catch (e) {} }
  function flag(name, on) { if (on) root.setAttribute(name, ''); else root.removeAttribute(name); }

  function applyState(id) {
    var s = STATES[id] || STATES.truck;
    root.setAttribute('data-connection', s.connection);
    if (s.vehicle) root.setAttribute('data-vehicle', s.vehicle); else root.removeAttribute('data-vehicle');
    flag('data-has-trailer', s.trailer);
    flag('data-has-ble', s.ble);
    flag('data-has-lte', s.lte);
    flag('data-has-sd', s.sd);
  }

  function applyTheme(theme) {
    if (theme === 'light' || theme === 'dark') root.setAttribute('data-theme', theme);
    else root.removeAttribute('data-theme');
  }

  if (!('serial' in navigator)) root.setAttribute('data-serial', 'unsupported');

  var state = read('tb-demo-state') || 'truck';
  applyState(state);
  applyTheme(read('tb-theme'));

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('input[name="demo-state"]').forEach(function (input) {
      input.checked = input.value === state;
      input.addEventListener('change', function () {
        state = input.value;
        write('tb-demo-state', state);
        applyState(state);
      });
    });

    var themeBtn = document.querySelector('[data-action="theme"]');
    if (themeBtn) {
      themeBtn.addEventListener('click', function () {
        var current = root.getAttribute('data-theme') ||
          (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light');
        var next = current === 'dark' ? 'light' : 'dark';
        applyTheme(next);
        write('tb-theme', next);
      });
    }
  });
})();
