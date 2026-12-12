const tabs = document.querySelectorAll('[data-tab]');
tabs.forEach(b => b.onclick = () => {
  document.querySelectorAll('.tab').forEach(t => t.hidden = t.id !== b.dataset.tab);
  tabs.forEach(t => t.classList.toggle('active',t===b));
});
tabs[0]?.click();
