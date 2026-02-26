// ── Journal Notifier — Frontend Logic ──────────────────────────────────────

const API = '';

// ── Navigation ────────────────────────────────────────────────────────────

document.querySelectorAll('.sidebar-nav a').forEach(link => {
    link.addEventListener('click', e => {
        e.preventDefault();
        const page = link.dataset.page;
        switchPage(page);
    });
});

function switchPage(page) {
    document.querySelectorAll('.sidebar-nav a').forEach(a => a.classList.remove('active'));
    document.querySelector(`[data-page="${page}"]`)?.classList.add('active');
    document.querySelectorAll('.page').forEach(p => p.classList.remove('active'));
    document.getElementById(`page-${page}`)?.classList.add('active');

    // Load data for the page
    if (page === 'journals') loadJournals();
    if (page === 'keywords') loadKeywords();
    if (page === 'settings') loadSettings();
    if (page === 'dashboard') loadDashboard();
}

// ── Toast ──────────────────────────────────────────────────────────────────

function toast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    const el = document.createElement('div');
    el.className = `toast ${type}`;
    el.textContent = message;
    container.appendChild(el);
    setTimeout(() => { el.style.opacity = '0'; setTimeout(() => el.remove(), 300); }, 3000);
}

// ── API helpers ───────────────────────────────────────────────────────────

async function api(method, path, body = null) {
    const opts = { method, headers: { 'Content-Type': 'application/json' } };
    if (body) opts.body = JSON.stringify(body);
    const res = await fetch(`${API}${path}`, opts);
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || '请求失败');
    return data;
}

// ── Journals ──────────────────────────────────────────────────────────────

async function loadJournals() {
    try {
        const journals = await api('GET', '/api/journals');
        const list = document.getElementById('journal-list');
        const count = document.getElementById('journal-count');
        count.textContent = `(${journals.length})`;

        if (!journals.length) {
            list.innerHTML = '<li class="empty-state"><div class="empty-icon">◉</div><p>暂无期刊，请添加</p></li>';
            return;
        }

        list.innerHTML = journals.map(j => `
      <li>
        <div style="flex:1;min-width:0;">
          <div class="item-name">${esc(j.name)}</div>
          <div class="item-meta">${esc(j.rss_url || '未设置 RSS')}</div>
        </div>
        <div class="item-actions">
          <button class="btn btn-danger" onclick="deleteJournal('${esc(j.name)}')">删除</button>
        </div>
      </li>
    `).join('');
    } catch (e) {
        toast(e.message, 'error');
    }
}

async function addJournal() {
    const name = document.getElementById('journal-name').value.trim();
    const rss = document.getElementById('journal-rss').value.trim();
    if (!name) { toast('请输入期刊名称', 'error'); return; }

    try {
        await api('POST', '/api/journals', { name, rss_url: rss });
        document.getElementById('journal-name').value = '';
        document.getElementById('journal-rss').value = '';
        toast(`已添加：${name}`);
        loadJournals();
        updateStats();
    } catch (e) {
        toast(e.message, 'error');
    }
}

async function deleteJournal(name) {
    if (!confirm(`确定删除期刊「${name}」？`)) return;
    try {
        await api('DELETE', `/api/journals/${encodeURIComponent(name)}`);
        toast(`已删除：${name}`);
        loadJournals();
        updateStats();
    } catch (e) {
        toast(e.message, 'error');
    }
}

// ── Keywords ──────────────────────────────────────────────────────────────

async function loadKeywords() {
    try {
        const data = await api('GET', '/api/keywords');
        ['author', 'title', 'abstract'].forEach(section => {
            const container = document.getElementById(`kw-tags-${section}`);
            const items = data[section] || [];
            if (!items.length) {
                container.innerHTML = '<span style="color:var(--text-muted);font-size:13px;">暂无</span>';
                return;
            }
            container.innerHTML = items.map(p => `
        <span class="keyword-tag">
          ${esc(p)}
          <span class="remove-kw" onclick="deleteKeyword('${section}', '${esc(p)}')">&times;</span>
        </span>
      `).join('');
        });
    } catch (e) {
        toast(e.message, 'error');
    }
}

async function addKeyword(section) {
    const input = document.getElementById(`kw-input-${section}`);
    const pattern = input.value.trim();
    if (!pattern) { toast('请输入关键词', 'error'); return; }

    try {
        await api('POST', '/api/keywords', { section, pattern });
        input.value = '';
        toast(`已添加到 ${section}`);
        loadKeywords();
        updateStats();
    } catch (e) {
        toast(e.message, 'error');
    }
}

async function deleteKeyword(section, pattern) {
    try {
        await api('DELETE', `/api/keywords/${section}/${encodeURIComponent(pattern)}`);
        toast(`已删除`);
        loadKeywords();
        updateStats();
    } catch (e) {
        toast(e.message, 'error');
    }
}

// ── Settings ──────────────────────────────────────────────────────────────

const SETTING_KEYS = [
    'DAYS_BACK',
    'LLM_RELEVANCE_TOPIC', 'LLM_RELEVANCE_SCORE_THRESHOLD',
    'NOTIFY_QQ', 'NOTIFY_EMAIL',
    'EMAIL_TO',
    'TIMEZONE', 'RUN_TIME',
];

const BOOL_KEYS = new Set(['NOTIFY_QQ', 'NOTIFY_EMAIL']);

async function loadSettings() {
    try {
        const data = await api('GET', '/api/settings');
        SETTING_KEYS.forEach(key => {
            const el = document.getElementById(`set-${key}`);
            if (!el) return;
            if (BOOL_KEYS.has(key)) {
                el.checked = data[key] === 'true' || data[key] === true;
            } else {
                el.value = data[key] || '';
            }
        });
    } catch (e) {
        toast(e.message, 'error');
    }
}

async function saveSettings() {
    const settings = {};
    SETTING_KEYS.forEach(key => {
        const el = document.getElementById(`set-${key}`);
        if (!el) return;
        if (BOOL_KEYS.has(key)) {
            settings[key] = el.checked ? 'true' : 'false';
        } else {
            settings[key] = el.value;
        }
    });

    try {
        await api('PUT', '/api/settings', { settings });
        toast('设置已保存');
        updateStats();
    } catch (e) {
        toast(e.message, 'error');
    }
}

// ── Dashboard ─────────────────────────────────────────────────────────────

async function loadDashboard() {
    await updateStats();
    await loadRunStatus();
}

async function updateStats() {
    try {
        const journals = await api('GET', '/api/journals');
        document.getElementById('stat-journals').textContent = journals.length;

        const keywords = await api('GET', '/api/keywords');
        const kwCount = (keywords.author?.length || 0) + (keywords.title?.length || 0) + (keywords.abstract?.length || 0);
        document.getElementById('stat-keywords').textContent = kwCount;

        const settings = await api('GET', '/api/settings');
        let channels = 0;
        if (settings.NOTIFY_QQ === 'true') channels++;
        if (settings.NOTIFY_EMAIL === 'true') channels++;
        document.getElementById('stat-channels').textContent = channels;
    } catch (e) { /* ignore */ }
}

async function loadRunStatus() {
    try {
        const status = await api('GET', '/api/status');
        const badge = document.getElementById('run-status-badge');
        if (status.running) {
            badge.className = 'status-badge running';
            badge.textContent = '运行中…';
        } else {
            badge.className = 'status-badge idle';
            badge.textContent = '空闲';
        }

        // Show last result if available
        if (status.last_result) {
            const el = document.getElementById('run-result');
            el.style.display = 'block';
            const output = status.last_result.stdout || status.last_result.stderr || '(无输出)';
            document.getElementById('run-output').textContent = output;
        }
    } catch (e) { /* ignore */ }
}

async function triggerRun() {
    const btn = document.getElementById('btn-run');
    btn.disabled = true;
    try {
        await api('POST', '/api/run');
        toast('运行已触发，正在检查论文更新…');
        const badge = document.getElementById('run-status-badge');
        badge.className = 'status-badge running';
        badge.textContent = '运行中…';
        // Poll status
        const poll = setInterval(async () => {
            try {
                const status = await api('GET', '/api/status');
                if (!status.running) {
                    clearInterval(poll);
                    btn.disabled = false;
                    badge.className = 'status-badge idle';
                    badge.textContent = '空闲';
                    if (status.last_result) {
                        const el = document.getElementById('run-result');
                        el.style.display = 'block';
                        const output = status.last_result.stdout || status.last_result.stderr || '(无输出)';
                        document.getElementById('run-output').textContent = output;
                        if (status.last_result.returncode === 0) {
                            toast('检查完成，结果已推送');
                        } else {
                            toast('运行出错，请检查配置', 'error');
                        }
                    }
                }
            } catch (e) { /* continue polling */ }
        }, 2000);
    } catch (e) {
        toast(e.message, 'error');
        btn.disabled = false;
    }
}

// ── Utilities ─────────────────────────────────────────────────────────────

function esc(str) {
    const div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
}

// Enter key support for inputs
document.addEventListener('keydown', e => {
    if (e.key !== 'Enter') return;
    const id = e.target.id;
    if (id === 'journal-name' || id === 'journal-rss') addJournal();
    if (id === 'kw-input-author') addKeyword('author');
    if (id === 'kw-input-title') addKeyword('title');
    if (id === 'kw-input-abstract') addKeyword('abstract');
});

// ── Init ──────────────────────────────────────────────────────────────────

loadDashboard();
