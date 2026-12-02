// Static previews link to the King's SSH tunnel. Flask supplies its own URL
// so the same pages also work when Flask runs on a different local port.
async function configureAdminLinks() {
  if (!['http:', 'https:'].includes(window.location.protocol)) return;

  try {
    const response = await fetch(new URL('../navigation-config', window.location.href), {
      cache: 'no-store',
      signal: AbortSignal.timeout(1500),
    });
    if (!response.ok) return;

    const config = await response.json();
    if (config.application !== 'movievault' || config.admin_url !== '/') return;

    document.querySelectorAll('a.side-switch').forEach((link) => {
      link.href = new URL(config.admin_url, response.url).href;
    });
  } catch {
    // A static preview has no Flask configuration; keep the tunnel link.
  }
}

const adminLinksReady = configureAdminLinks();
document.querySelectorAll('a.side-switch').forEach((link) => {
  link.addEventListener('click', async (event) => {
    if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    await adminLinksReady;
    window.location.assign(link.href);
  });
});
