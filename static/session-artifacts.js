// Public links use Claude's embed. Private links stay in the user's browser.
// Source previews run only on request, in an opaque-origin, network-restricted frame.
(function () {
  'use strict';
  function link(raw) {
    // Read only the URL. Never insert arbitrary pasted iframe markup.
    const embedCode = /^\s*<iframe\b[^>]*?\ssrc=["']([^"']+)["']/i.exec(String(raw));
    if (embedCode) raw = embedCode[1].replace(/&amp;/g, '&');
    let url;
    try { url = new URL(raw); } catch { return null; }
    if (!['https://claude.ai', 'https://claude.site'].includes(url.origin) || url.username || url.password) return null;
    const match = url.pathname.match(/^\/(public\/)?artifacts\/([a-z0-9_-]{6,128})(?:\/embed)?\/?$/i);
    if (!match) return null;
    if (!match[1]) return { external: url.href };
    return {
      external: url.hostname === 'claude.ai' ? url.href : 'https://claude.ai/public/artifacts/' + match[2],
      embed: url.pathname.endsWith('/embed') ? url.href : 'https://claude.site/public/artifacts/' + match[2] + '/embed',
    };
  }

  // Fetch pinned compiler/runtime bytes only when a React preview is requested.
  // No source or session data is submitted to a remote build service.
  const libraries = [
    ['react@18.3.1/umd/react.production.min.js', 'DGyLxAyjq0f9SPpVevD6IgztCFlnMF6oW/XQGmfe+IsZ8TqEiDrcHkMLKI6fiB/Z'],
    ['react-dom@18.3.1/umd/react-dom.production.min.js', 'gTGxhz21lVGYNMcdJOyq01Edg0jhn/c22nsx0kyqP0TxaV5WVdsSH1fSDUf5YJj1'],
    ['@babel/standalone@7.26.10/babel.min.js', 'BcI7nduYchENm39cFMEVJXHEE7fwHONANyn/pY2YTa+BNtrWF2bKBZeI0wqVithi'],
  ];
  let runtime;
  function renderReact(source) {
    try {
      const exports = {};
      const require = name => {
        if (name === 'react') return React;
        if (name === 'react-dom/client' || name === 'react-dom') return ReactDOM;
        throw Error('Unsupported import: ' + name + '. This preview includes React and ReactDOM.');
      };
      const js = Babel.transform(source, {
        filename: 'preview.tsx', presets: ['typescript', 'react'], plugins: ['transform-modules-commonjs'],
      }).code;
      const fallback = /function\s+([A-Z]\w*)\s*\(/.exec(source)?.[1] || 'App';
      const component = new Function('exports', 'require', js +
        '\nreturn exports.default || (typeof ' + fallback + '==="function" ? ' + fallback + ' : null)')(exports, require);
      if (component) ReactDOM.createRoot(document.getElementById('root')).render(React.createElement(component));
      else if (!/\.render\s*\(/.test(source)) throw Error('Export a default React component to preview it.');
    } catch (error) { document.body.textContent = error.message; }
  }
  // Runs in the opaque frame. An explicit picker click sends a short description,
  // never a command or an edit. The parent treats every value as untrusted text.
  function installPicker() {
    let picking = false;
    window.addEventListener('message', event => {
      if (event.source !== parent || event.data?.type !== 'ccc-pick') return;
      picking = event.data.enabled === true;
      document.documentElement.style.cursor = picking ? 'crosshair' : '';
    });
    window.addEventListener('click', event => {
      if (!picking || !(event.target instanceof Element)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      picking = false;
      document.documentElement.style.cursor = '';
      const target = event.target;
      const parts = [];
      for (let el = target; el && el !== document.body && parts.length < 6; el = el.parentElement) {
        if (el.id) { parts.unshift('#' + CSS.escape(el.id)); break; }
        const index = el.parentElement ? Array.from(el.parentElement.children).indexOf(el) + 1 : 1;
        parts.unshift(el.localName + ':nth-child(' + index + ')');
      }
      parent.postMessage({ type: 'ccc-picked', selector: parts.join(' > ').slice(0, 240),
        label: (target.getAttribute('aria-label') || target.textContent || '').trim().slice(0, 100),
        position: [event.clientX, event.clientY, innerWidth, innerHeight].map(Math.round) }, '*');
    }, true);
  }
  async function preview(frame, language, source) {
    frame.setAttribute('sandbox', 'allow-scripts');
    frame.referrerPolicy = 'no-referrer';
    const policy = "default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; script-src 'unsafe-inline' 'unsafe-eval'";
    const head = '<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="' + policy + '"><script>(' + installPicker.toString() + ')()</script>';
    if (/^(html|svg)$/i.test(language)) {
      frame.srcdoc = head + source;
      return;
    }
    if (!runtime) runtime = Promise.all(libraries.map(async ([path, hash]) => {
      const res = await fetch('https://cdn.jsdelivr.net/npm/' + path, {
        integrity: 'sha384-' + hash, credentials: 'omit', referrerPolicy: 'no-referrer',
      });
      if (!res.ok) throw Error('Preview runtime unavailable');
      return res.text();
    })).catch(error => { runtime = null; throw error; });
    const scripts = (await runtime).map(js => '<script>' + js.replace(/<\/script/gi, '<\\/script') + '</script>').join('');
    frame.srcdoc = head + '<body><main id="root"></main>' + scripts + '<script>(' +
      renderReact.toString() + ')(' + JSON.stringify(source).replace(/</g, '\\u003c') + ')</script>';
  }
  window.CCCArtifacts = { link, preview };
})();
