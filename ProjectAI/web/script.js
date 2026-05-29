// script.js - Godot Codex UI
// Frontend logic for the Godot Codex AI assistant.

// ===== API HELPER & UTILITIES =====
async function apiFetch(path, opts = {}) {
    const headers = Object.assign({ 'Content-Type': 'application/json' }, opts.headers || {});
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    if (!res.ok) {
        const text = await res.text().catch(() => '');
        throw new Error('API ' + res.status + ': ' + text);
    }
    const ct = res.headers.get('content-type') || '';
    if (ct.includes('application/json')) return await res.json();
    return await res.text();
}

function escapeHtml(s) {
    if (s === null || s === undefined) return '';
    return String(s)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function renderMarkdown(text) {
    if (!text) return '';
    let html = escapeHtml(text);
    html = html.replace(/```(\w+)?\n([\s\S]*?)```/g, (m, lang, code) => {
        const language = lang || 'text';
        return '<div class="code-block"><div class="code-file-path">' + escapeHtml(language) +
               '</div><pre><code class="code-editor language-' + escapeHtml(language) + '">' +
               code + '</code></pre><button class="apply-button" data-language="' + escapeHtml(language) +
               '">Apply</button></div>';
    });
    html = html.replace(/`([^`\n]+)`/g, '<code>$1</code>');
    html = html.replace(/\*\*([^*\n]+)\*\*/g, '<strong>$1</strong>');
    html = html.replace(/\*([^*\n]+)\*/g, '<em>$1</em>');
    html = html.replace(/\n/g, '<br>');
    return html;
}

// ===== GLOBAL STATE =====
let projectPath = null;
let customModels = [];
let customTopics = [];
let generalSettings = {};
let sessionTabs = [];
let activeSessionId = null;
let selectedAgents = new Set();
let ws = null;
let wsReconnectAttempts = 0;
let wsReconnectTimer = null;
let pendingApprovals = new Map();
let contextMenuSessionId = null;
let currentStreamingMessage = null;
let currentStreamingAgent = null;

// ===== DOM ELEMENT CACHE =====
const welcomeScreen = document.getElementById('welcome-screen');
const welcomeRecentProjects = document.getElementById('welcome-recent-projects');
const welcomeOpenProject = document.getElementById('welcome-open-project');
const folderInput = document.getElementById('folder-input');

const sidebar = document.getElementById('sidebar');
const splitter = document.getElementById('splitter');
const fileTree = document.getElementById('file-tree');
const projectPathDisplay = document.getElementById('project-path-display');
const openProjectBtn = document.getElementById('open-project');
const openJsonSessionBtn = document.getElementById('open-json-session');
const openSettingsBtn = document.getElementById('open-settings');
const savedSessionsSection = document.getElementById('saved-sessions-section');
const savedSessionsList = document.getElementById('saved-sessions-list');

const sessionTabsEl = document.getElementById('session-tabs');
const chatSection = document.getElementById('chat-section');
const chatHeader = document.getElementById('chat-header');
const modelSelection = document.getElementById('model-selection');
const exportSessionBtn = document.getElementById('export-session');
const agentSelection = document.getElementById('agent-selection');
const approvalControls = document.getElementById('approval-controls');
const approvalModeSelect = document.getElementById('approval-mode-select');
const chatMessages = document.getElementById('chat-messages');
const chatForm = document.getElementById('chat-form');
const chatInput = document.getElementById('chat-input');
const clearChatBtn = document.getElementById('clear-chat');
const diffPanel = document.getElementById('diff-panel');
const diffContent = document.getElementById('diff-content');
const diffToggle = document.getElementById('diff-toggle');

const settingsModal = document.getElementById('settings-modal');
const projectSelector = document.getElementById('project-selector');
const projectPathInput = document.getElementById('project-path');
const browseProjectBtn = document.getElementById('browse-project');
const jsonImportInput = document.getElementById('json-import-input');
const importJsonSessionBtn = document.getElementById('import-json-session-btn');
const confirmProjectBtn = document.getElementById('confirm-project');
const projectErrors = document.getElementById('project-errors');

const generalTheme = document.getElementById('general-theme');
const generalLanguage = document.getElementById('general-language');
const generalApprovalMode = document.getElementById('general-approval-mode');
const generalAutosave = document.getElementById('general-autosave');
const saveGeneralSettingsBtn = document.getElementById('save-general-settings');

const modelsContainer = document.getElementById('models-container');
const addModelBtn = document.getElementById('add-model');
const saveModelBtn = document.getElementById('save-models');

const topicsContainer = document.getElementById('topics-container');
const addTopicBtn = document.getElementById('add-topic');
const saveTopicsBtn = document.getElementById('save-topics');

const sessionNameInput = document.getElementById('session-name');
const sessionModelSelection = document.getElementById('session-model-selection');
const sessionTopicsSelection = document.getElementById('session-topics-selection');
const sessionSystemPrompt = document.getElementById('session-system-prompt');
const sessionApprovalMode = document.getElementById('session-approval-mode');
const sessionTemperature = document.getElementById('session-temperature');
const sessionMaxTokens = document.getElementById('session-max-tokens');
const saveSessionSettingsBtn = document.getElementById('save-session-settings');

const projectNameInput = document.getElementById('project-name');
const projectDescription = document.getElementById('project-description');
const projectLanguage = document.getElementById('project-language');
const projectModelSelection = document.getElementById('project-model-selection');
const projectTopicsSelection = document.getElementById('project-topics-selection');
const projectIgnorePatterns = document.getElementById('project-ignore-patterns');
const projectSystemPromptPrefix = document.getElementById('project-system-prompt-prefix');
const saveProjectSettingsBtn = document.getElementById('save-project-settings');

const sessionContextMenu = document.getElementById('session-context-menu');

// ===== MODAL HELPERS =====
function openModal(el) {
    if (!el) return;
    el.style.display = 'flex';
    el.classList.add('open');
}

function closeModal(el) {
    if (!el) return;
    el.style.display = 'none';
    el.classList.remove('open');
}

document.querySelectorAll('.close-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
        const modal = e.target.closest('.modal');
        if (modal) closeModal(modal);
    });
});

document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
        document.querySelectorAll('.modal.open').forEach(m => closeModal(m));
    }
});

document.querySelectorAll('.settings-tab').forEach(tab => {
    tab.addEventListener('click', () => {
        const target = tab.dataset.tab;
        document.querySelectorAll('.settings-tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.settings-panel').forEach(p => p.classList.remove('active'));
        tab.classList.add('active');
        const panel = document.getElementById(target + '-settings');
        if (panel) panel.classList.add('active');
    });
});

// ===== PROJECT LIFECYCLE =====
async function loadRecentProjects() {
    try {
        const res = await apiFetch('/api/projects/recent');
        const projects = res.projects || [];
        if (!welcomeRecentProjects) return;
        welcomeRecentProjects.innerHTML = '';
        if (!projects.length) {
            welcomeRecentProjects.innerHTML = '<div class="empty-hint">No recent projects.</div>';
            return;
        }
        projects.forEach(p => {
            const div = document.createElement('div');
            div.className = 'welcome-recent-project';
            div.textContent = p;
            div.addEventListener('click', () => openProject(p));
            welcomeRecentProjects.appendChild(div);
        });
    } catch (e) {
        console.error('Error loading recent projects:', e);
    }
}

async function openProject(path) {
    if (!path) return;
    projectPath = path;
    if (projectPathDisplay) projectPathDisplay.textContent = path;
    closeModal(welcomeScreen);
    closeModal(projectSelector);

    // Ensure at least one agent is configured so create_project succeeds
    let agents = customModels.length ? customModels.map(m => m.nickname || m.model_name) : [];
    if (agents.length === 0) {
        try {
            const res = await apiFetch('/api/settings/models');
            const models = res.models || [];
            agents = models.map(m => m.nickname || m.model_name).filter(Boolean);
        } catch (e) {
            console.error('Error loading models for new session:', e);
        }
    }

    try {
        const created = await apiFetch('/api/projects', {
            method: 'POST',
            body: JSON.stringify({
                project_path: path,
                agents: agents,
                name: 'Session 1',
                defaultModel: agents[0] || 'default'
            })
        });
        activeSessionId = created.session_id;
    } catch (e) {
        console.error('Error creating session:', e);
    }

    await loadAllSettings();
    await loadFileTree('/');
    await loadSavedSessions();
    renderAgentCheckboxes();
    renderModelSelection();
    renderSessionTabs();
    connectWebSocket();
}

if (welcomeOpenProject) welcomeOpenProject.addEventListener('click', () => openModal(projectSelector));
if (openProjectBtn) openProjectBtn.addEventListener('click', () => openModal(projectSelector));
if (browseProjectBtn) browseProjectBtn.addEventListener('click', () => folderInput && folderInput.click());

if (folderInput) folderInput.addEventListener('change', (e) => {
    const files = e.target.files;
    if (files && files.length) {
        const first = files[0];
        let p = first.path || first.webkitRelativePath || '';
        if (p && p.indexOf('/') !== -1) p = p.split('/')[0];
        if (projectPathInput) projectPathInput.value = p;
    }
});

if (confirmProjectBtn) confirmProjectBtn.addEventListener('click', () => {
    const p = projectPathInput && projectPathInput.value.trim();
    if (!p) {
        if (projectErrors) projectErrors.textContent = 'Please enter a project path';
        return;
    }
    if (projectErrors) projectErrors.textContent = '';
    openProject(p);
});

// ===== FILE TREE =====
async function loadFileTree(path) {
    if (!projectPath || !fileTree) return;
    try {
        const res = await apiFetch('/api/files?project_path=' + encodeURIComponent(projectPath) + '&path=' + encodeURIComponent(path || '/'));
        const items = res.items || [];
        fileTree.innerHTML = '';
        items.sort((a, b) => {
            if (a.is_dir !== b.is_dir) return a.is_dir ? -1 : 1;
            return a.name.localeCompare(b.name);
        });
        items.forEach(item => {
            const li = document.createElement('li');
            const row = document.createElement('div');
            row.className = 'tree-item-row';
            const icon = document.createElement('span');
            icon.className = item.is_dir ? 'expand-icon' : 'file-icon';
            icon.textContent = item.is_dir ? '▸' : '·';
            const name = document.createElement('span');
            name.className = 'file-name';
            name.textContent = item.name;
            row.append(icon, name);
            row.addEventListener('click', () => {
                if (item.is_dir) {
                    loadFileTree('/' + item.path);
                } else {
                    addFileToContext(item.path);
                }
            });
            li.appendChild(row);
            fileTree.appendChild(li);
        });
    } catch (e) {
        console.error('Error loading file tree:', e);
    }
}

async function addFileToContext(filePath) {
    if (!activeSessionId) return;
    try {
        await apiFetch('/api/files/context?session_id=' + encodeURIComponent(activeSessionId) + '&file_path=' + encodeURIComponent(filePath), {
            method: 'POST'
        });
    } catch (e) {
        console.error('Error adding file to context:', e);
    }
}

// ===== SESSIONS =====
async function loadSavedSessions() {
    if (!projectPath || !savedSessionsList) return;
    try {
        const res = await apiFetch('/api/sessions/list?project_path=' + encodeURIComponent(projectPath));
        sessionTabs = (res.sessions || []).map(s => ({ id: s.session_id, name: s.name, message_count: s.message_count }));
        savedSessionsList.innerHTML = '';
        sessionTabs.forEach(s => {
            const li = document.createElement('li');
            li.className = 'saved-session-item' + (s.id === activeSessionId ? ' active' : '');
            const nameSpan = document.createElement('span');
            nameSpan.className = 'session-name';
            nameSpan.textContent = s.name;
            const delBtn = document.createElement('button');
            delBtn.className = 'delete-session-btn';
            delBtn.textContent = '×';
            delBtn.addEventListener('click', async (e) => {
                e.stopPropagation();
                if (!confirm('Delete session "' + s.name + '"?')) return;
                try {
                    await fetch('/api/sessions/' + s.id + '?project_path=' + encodeURIComponent(projectPath), { method: 'DELETE' });
                    await loadSavedSessions();
                    if (activeSessionId === s.id) chatMessages.innerHTML = '';
                } catch (err) { console.error(err); }
            });
            li.append(nameSpan, delBtn);
            li.addEventListener('click', () => loadSessionMessages(s.id));
            savedSessionsList.appendChild(li);
        });
        renderSessionTabs();
    } catch (e) {
        console.error('Error loading saved sessions:', e);
    }
}

async function loadSessionMessages(sessionId) {
    if (!sessionId || !projectPath) return;
    try {
        const data = await apiFetch('/api/sessions/' + sessionId + '?project_path=' + encodeURIComponent(projectPath));
        activeSessionId = sessionId;
        chatMessages.innerHTML = '';
        (data.messages || []).forEach(msg => renderChatMessage(msg.role, msg.content, msg.agent));
        if (sessionNameInput) sessionNameInput.value = data.name || '';
        if (sessionSystemPrompt) sessionSystemPrompt.value = data.system_prompt || '';
        if (sessionApprovalMode) sessionApprovalMode.value = data.approval_mode || 'suggest';
        if (sessionTemperature) sessionTemperature.value = data.temperature ?? 0.7;
        if (sessionMaxTokens) sessionMaxTokens.value = data.max_tokens ?? 4096;
        renderSessionSettings(data);
        renderSessionTabs();
        connectWebSocket();
    } catch (e) {
        console.error('Error loading session:', e);
    }
}

function renderSessionTabs() {
    if (!sessionTabsEl) return;
    sessionTabsEl.innerHTML = '';
    sessionTabs.forEach(s => {
        const tab = document.createElement('div');
        tab.className = 'session-tab' + (s.id === activeSessionId ? ' active' : '');
        tab.textContent = s.name;
        tab.addEventListener('click', () => loadSessionMessages(s.id));
        sessionTabsEl.appendChild(tab);
    });
    const addTab = document.createElement('div');
    addTab.className = 'session-tab add-session';
    addTab.textContent = '+ New';
    addTab.addEventListener('click', createNewSession);
    sessionTabsEl.appendChild(addTab);
}

async function createNewSession() {
    if (!projectPath) return;
    const agents = customModels.map(m => m.nickname || m.model_name).filter(Boolean);
    try {
        const created = await apiFetch('/api/projects', {
            method: 'POST',
            body: JSON.stringify({
                project_path: projectPath,
                agents: agents,
                name: 'Session ' + (sessionTabs.length + 1),
                defaultModel: agents[0] || 'default'
            })
        });
        await loadSavedSessions();
        await loadSessionMessages(created.session_id);
    } catch (e) {
        console.error('Error creating new session:', e);
    }
}

if (exportSessionBtn) exportSessionBtn.addEventListener('click', async () => {
    if (!activeSessionId || !projectPath) return;
    try {
        const res = await fetch('/api/sessions/' + activeSessionId + '/export?project_path=' + encodeURIComponent(projectPath));
        const data = await res.json();
        const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = (data.name || 'session') + '.json';
        a.click();
        URL.revokeObjectURL(url);
    } catch (e) {
        console.error('Error exporting session:', e);
    }
});

if (openJsonSessionBtn) openJsonSessionBtn.addEventListener('click', () => {
    if (jsonImportInput) jsonImportInput.click();
});
if (importJsonSessionBtn) importJsonSessionBtn.addEventListener('click', () => {
    if (jsonImportInput) jsonImportInput.click();
});

if (jsonImportInput) jsonImportInput.addEventListener('change', async (e) => {
    const file = e.target.files && e.target.files[0];
    if (!file) return;
    if (!projectPath) { alert('Open a project first'); return; }
    try {
        const text = await file.text();
        const sessionData = JSON.parse(text);
        const res = await apiFetch('/api/sessions/import', {
            method: 'POST',
            body: JSON.stringify({ project_path: projectPath, session_data: sessionData })
        });
        await loadSavedSessions();
        await loadSessionMessages(res.session_id);
    } catch (err) {
        console.error('Error importing JSON session:', err);
        alert('Failed to import session');
    } finally {
        jsonImportInput.value = '';
    }
});

// ===== MODELS / AGENTS (dynamic) =====
function createModelRow(model = {}) {
    const row = document.createElement('div');
    row.className = 'model-row';
    const nickname = document.createElement('input');
    nickname.type = 'text';
    nickname.placeholder = 'Nickname';
    nickname.value = model.nickname || '';
    nickname.className = 'model-nickname';
    const modelName = document.createElement('input');
    modelName.type = 'text';
    modelName.placeholder = 'Model name (e.g. glm-5.1)';
    modelName.value = model.model_name || '';
    modelName.className = 'model-name';
    const endpoint = document.createElement('input');
    endpoint.type = 'text';
    endpoint.placeholder = 'Endpoint URL';
    endpoint.value = model.endpoint || '';
    endpoint.className = 'model-endpoint';
    const apiKey = document.createElement('input');
    apiKey.type = 'password';
    apiKey.placeholder = 'API key';
    apiKey.value = model.api_key || '';
    apiKey.className = 'model-api-key';
    const provider = document.createElement('select');
    provider.className = 'model-provider';
    ['openai_compatible', 'anthropic', 'custom'].forEach(p => {
        const opt = document.createElement('option');
        opt.value = p; opt.textContent = p;
        if ((model.provider_type || 'openai_compatible') === p) opt.selected = true;
        provider.appendChild(opt);
    });
    const temperature = document.createElement('input');
    temperature.type = 'number';
    temperature.min = '0'; temperature.max = '2'; temperature.step = '0.1';
    temperature.value = model.temperature ?? 0.7;
    temperature.className = 'model-temperature';
    const maxTokens = document.createElement('input');
    maxTokens.type = 'number';
    maxTokens.min = '256'; maxTokens.max = '128000';
    maxTokens.value = model.max_tokens ?? 4096;
    maxTokens.className = 'model-max-tokens';
    const isDefault = document.createElement('input');
    isDefault.type = 'checkbox';
    isDefault.checked = !!model.is_default;
    isDefault.className = 'model-is-default';
    isDefault.addEventListener('change', () => {
        if (isDefault.checked) {
            modelsContainer.querySelectorAll('.model-is-default').forEach(cb => {
                if (cb !== isDefault) cb.checked = false;
            });
        }
    });
    const defaultLabel = document.createElement('label');
    defaultLabel.append(isDefault, document.createTextNode(' Default'));
    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'remove-model-button';
    removeBtn.textContent = 'Remove';
    removeBtn.addEventListener('click', () => row.remove());
    row.append(nickname, modelName, endpoint, apiKey, provider, temperature, maxTokens, defaultLabel, removeBtn);
    return row;
}

function renderModelSettings(models = []) {
    if (!modelsContainer) return;
    modelsContainer.innerHTML = '';
    if (!models.length) {
        modelsContainer.innerHTML = '<div class="empty-models">No models configured. Click "Add Model" to begin.</div>';
        return;
    }
    models.forEach(m => modelsContainer.appendChild(createModelRow(m)));
}

function renderAgentCheckboxes() {
    if (!agentSelection) return;
    agentSelection.innerHTML = '';
    if (!customModels.length) {
        agentSelection.innerHTML = '<span class="empty-hint">No agents — configure a model in Settings → Models.</span>';
        return;
    }
    customModels.forEach(m => {
        const name = m.nickname || m.model_name;
        if (!name) return;
        const label = document.createElement('label');
        label.className = 'agent-checkbox';
        const cb = document.createElement('input');
        cb.type = 'checkbox';
        cb.value = name;
        cb.checked = selectedAgents.has(name) || (m.is_default && selectedAgents.size === 0);
        if (cb.checked) selectedAgents.add(name);
        cb.addEventListener('change', () => {
            if (cb.checked) selectedAgents.add(name);
            else selectedAgents.delete(name);
        });
        label.append(cb, document.createTextNode(' ' + name));
        agentSelection.appendChild(label);
    });
}

function renderModelSelection() {
    if (!modelSelection) return;
    modelSelection.innerHTML = '';
    const select = document.createElement('select');
    select.className = 'model-select';
    if (!customModels.length) {
        const opt = document.createElement('option');
        opt.value = ''; opt.textContent = 'No models';
        select.appendChild(opt);
    } else {
        customModels.forEach(m => {
            const opt = document.createElement('option');
            opt.value = m.nickname || m.model_name;
            opt.textContent = m.nickname ? m.nickname + ' (' + m.model_name + ')' : m.model_name;
            if (m.is_default) opt.selected = true;
            select.appendChild(opt);
        });
    }
    modelSelection.appendChild(select);
}

async function loadSettings() {
    try {
        const res = await apiFetch('/api/settings/models');
        customModels = res.models || [];
        renderModelSettings(customModels);
        renderAgentCheckboxes();
        renderModelSelection();
    } catch (e) {
        console.error('Error loading models:', e);
    }
}

if (addModelBtn) addModelBtn.addEventListener('click', () => {
    const empty = modelsContainer.querySelector('.empty-models');
    if (empty) modelsContainer.innerHTML = '';
    modelsContainer.appendChild(createModelRow());
});

if (saveModelBtn) saveModelBtn.addEventListener('click', async () => {
    const rows = modelsContainer.querySelectorAll('.model-row');
    const models = Array.from(rows).map(row => ({
        nickname: row.querySelector('.model-nickname').value.trim(),
        model_name: row.querySelector('.model-name').value.trim(),
        endpoint: row.querySelector('.model-endpoint').value.trim(),
        api_key: row.querySelector('.model-api-key').value,
        provider_type: row.querySelector('.model-provider').value,
        temperature: parseFloat(row.querySelector('.model-temperature').value) || 0.7,
        max_tokens: parseInt(row.querySelector('.model-max-tokens').value) || 4096,
        is_default: row.querySelector('.model-is-default').checked
    })).filter(m => m.nickname || m.model_name);
    try {
        await apiFetch('/api/settings/models', { method: 'POST', body: JSON.stringify(models) });
        customModels = models;
        renderAgentCheckboxes();
        renderModelSelection();
        renderSessionSettings();
        renderProjectSettings();
        alert('Models saved');
    } catch (e) {
        console.error('Error saving models:', e);
        alert('Failed to save models');
    }
});

// ===== CHAT & WEBSOCKET =====
function renderChatMessage(role, content, agent) {
    if (!chatMessages) return null;
    const wrap = document.createElement('div');
    wrap.className = 'message ' + (role === 'user' ? 'user' : 'agent');
    const header = document.createElement('div');
    header.className = 'message-header';
    header.textContent = role === 'user' ? 'You' : (agent || 'assistant');
    const body = document.createElement('div');
    body.className = 'message-content';
    body.innerHTML = renderMarkdown(content || '');
    wrap.append(header, body);
    chatMessages.appendChild(wrap);
    chatMessages.scrollTop = chatMessages.scrollHeight;
    return body;
}

function connectWebSocket() {
    if (!activeSessionId) return;
    if (ws && ws.readyState === WebSocket.OPEN) return;
    try { if (ws) ws.close(); } catch (e) {}
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    ws = new WebSocket(proto + '//' + location.host + '/stream');
    ws.addEventListener('open', () => { wsReconnectAttempts = 0; });
    ws.addEventListener('message', (ev) => {
        let data;
        try { data = JSON.parse(ev.data); } catch (e) { return; }
        if (data.requires_approval) {
            pendingApprovals.set(data.action_id, data);
            renderApprovalBanner(data);
            return;
        }
        if (data.is_partial) {
            if (!currentStreamingMessage || currentStreamingAgent !== data.agent) {
                currentStreamingMessage = renderChatMessage('assistant', '', data.agent);
                currentStreamingAgent = data.agent;
                currentStreamingMessage._raw = '';
            }
            currentStreamingMessage._raw += data.message || '';
            currentStreamingMessage.innerHTML = renderMarkdown(currentStreamingMessage._raw);
            chatMessages.scrollTop = chatMessages.scrollHeight;
            return;
        }
        if (data.is_complete) {
            currentStreamingMessage = null;
            currentStreamingAgent = null;
            return;
        }
        renderChatMessage('assistant', data.message || '', data.agent);
    });
    ws.addEventListener('close', () => {
        if (!activeSessionId) return;
        wsReconnectAttempts += 1;
        const delay = Math.min(10000, 500 * Math.pow(2, wsReconnectAttempts));
        clearTimeout(wsReconnectTimer);
        wsReconnectTimer = setTimeout(connectWebSocket, delay);
    });
    ws.addEventListener('error', () => { try { ws.close(); } catch (e) {} });
}

function renderApprovalBanner(data) {
    const banner = document.createElement('div');
    banner.className = 'message agent approval-banner';
    banner.innerHTML = '<div class="message-header">Approval needed</div><div class="message-content">' + escapeHtml(data.message || '') + '</div>';
    const approve = document.createElement('button');
    approve.textContent = 'Approve';
    approve.addEventListener('click', async () => {
        try { await apiFetch('/api/approval/' + data.action_id + '/approve', { method: 'POST' }); banner.remove(); } catch (e) { console.error(e); }
    });
    const reject = document.createElement('button');
    reject.textContent = 'Reject';
    reject.addEventListener('click', async () => {
        try { await apiFetch('/api/approval/' + data.action_id + '/reject', { method: 'POST' }); banner.remove(); } catch (e) { console.error(e); }
    });
    banner.append(approve, reject);
    chatMessages.appendChild(banner);
    chatMessages.scrollTop = chatMessages.scrollHeight;
}

if (chatForm) chatForm.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = chatInput.value.trim();
    if (!text || !activeSessionId) return;
    const agentsToSend = Array.from(selectedAgents);
    if (!agentsToSend.length) {
        alert('Select at least one agent.');
        return;
    }
    renderChatMessage('user', text, null);
    const modelSelect = modelSelection && modelSelection.querySelector('select');
    const model = modelSelect ? modelSelect.value : 'default';
    if (!ws || ws.readyState !== WebSocket.OPEN) connectWebSocket();
    const send = () => {
        agentsToSend.forEach(agent => {
            try {
                ws.send(JSON.stringify({
                    message: text,
                    agent: agent,
                    session_id: activeSessionId,
                    model: model,
                    project_path: projectPath
                }));
            } catch (err) { console.error('WS send error:', err); }
        });
    };
    if (ws.readyState === WebSocket.OPEN) send();
    else ws.addEventListener('open', send, { once: true });
    chatInput.value = '';
});

if (approvalModeSelect) approvalModeSelect.addEventListener('change', async () => {
    try {
        await apiFetch('/api/approval/mode?mode=' + encodeURIComponent(approvalModeSelect.value), { method: 'POST' });
    } catch (e) { console.error('Error setting approval mode:', e); }
});

if (diffToggle && diffPanel) diffToggle.addEventListener('click', () => {
    const content = diffPanel.querySelector('.panel-content');
    const hidden = content.style.display === 'none';
    content.style.display = hidden ? 'block' : 'none';
    diffToggle.textContent = hidden ? '−' : '+';
});

if (openSettingsBtn) openSettingsBtn.addEventListener('click', async () => {
    await loadAllSettings();
    openModal(settingsModal);
});

// Clear chat handler
clearChatBtn.onclick = () => {
    if (!confirm('Clear all chat messages?')) return;
    chatMessages.innerHTML = '';
};

// ===== TOPICS CRUD =====
function createTopicRow(topic = {}) {
    const card = document.createElement('div');
    card.className = 'topic-card';
    const idInput = document.createElement('input');
    idInput.type = 'hidden';
    idInput.className = 'topic-id';
    idInput.value = topic.id || 'topic-' + Date.now() + '-' + Math.random().toString(36).slice(2, 6);
    const nameInput = document.createElement('input');
    nameInput.type = 'text';
    nameInput.placeholder = 'Topic name';
    nameInput.value = topic.name || '';
    nameInput.className = 'topic-input';
    const descInput = document.createElement('input');
    descInput.type = 'text';
    descInput.placeholder = 'Short description';
    descInput.value = topic.description || '';
    descInput.className = 'topic-input';
    const promptInput = document.createElement('textarea');
    promptInput.placeholder = 'System prompt for this topic';
    promptInput.value = topic.system_prompt || '';
    promptInput.className = 'topic-textarea';
    promptInput.rows = 2;
    const colorInput = document.createElement('input');
    colorInput.type = 'color';
    colorInput.value = topic.color || '#4ec9b0';
    colorInput.className = 'topic-color-input';
    colorInput.title = 'Topic color';
    const iconInput = document.createElement('input');
    iconInput.type = 'text';
    iconInput.placeholder = 'Icon emoji';
    iconInput.value = topic.icon || '📝';
    iconInput.className = 'topic-icon-input';
    iconInput.maxLength = 2;
    const removeBtn = document.createElement('button');
    removeBtn.type = 'button';
    removeBtn.className = 'remove-model-button';
    removeBtn.textContent = 'Remove';
    removeBtn.onclick = () => card.remove();
    const row1 = document.createElement('div');
    row1.className = 'topic-row';
    row1.append(nameInput, descInput, colorInput, iconInput, removeBtn);
    const row2 = document.createElement('div');
    row2.className = 'topic-row';
    row2.append(promptInput);
    card.append(idInput, row1, row2);
    return card;
}

function renderTopicSettings(topics = []) {
    if (!topicsContainer) return;
    topicsContainer.innerHTML = '';
    if (!topics.length) {
        topicsContainer.innerHTML = '<div class="empty-models">No topics configured yet.</div>';
    }
    topics.forEach(topic => {
        topicsContainer.appendChild(createTopicRow(topic));
    });
}

if (addTopicBtn) {
    addTopicBtn.onclick = () => {
        if (topicsContainer.querySelector('.empty-models')) {
            topicsContainer.innerHTML = '';
        }
        topicsContainer.appendChild(createTopicRow());
    };
}

if (saveTopicsBtn) {
    saveTopicsBtn.onclick = async () => {
        try {
            const cards = topicsContainer.querySelectorAll('.topic-card');
            const topics = Array.from(cards).map(card => {
                const inputs = card.querySelectorAll('input');
                const textareas = card.querySelectorAll('textarea');
                return {
                    id: card.querySelector('.topic-id')?.value || 'topic-' + Date.now(),
                    name: inputs[0]?.value.trim() || '',
                    description: inputs[1]?.value.trim() || '',
                    system_prompt: textareas[0]?.value || '',
                    color: inputs[2]?.value || '#4ec9b0',
                    icon: inputs[3]?.value || '\u{1f4dd}'
                };
            }).filter(t => t.name);
            await apiFetch('/api/settings/topics', { method: 'POST', body: JSON.stringify(topics) });
            customTopics = topics;
            renderTopicSettings(topics);
            renderSessionSettings();
            renderProjectSettings();
            alert('Topics saved');
        } catch (e) {
            console.error('Error saving topics:', e);
            alert('Failed to save topics');
        }
    };
}

// ===== GENERAL SETTINGS =====
async function loadGeneralSettings() {
    try {
        const res = await apiFetch('/api/settings/general');
        const g = res.general || {};
        if (generalTheme) generalTheme.value = g.theme || 'dark';
        if (generalLanguage) generalLanguage.value = g.language || 'en';
        if (generalApprovalMode) generalApprovalMode.value = g.default_approval_mode || 'suggest';
        if (generalAutosave) generalAutosave.value = g.autosave_interval || 30;
    } catch (e) {
        console.error('Error loading general settings:', e);
    }
}

if (saveGeneralSettingsBtn) {
    saveGeneralSettingsBtn.onclick = async () => {
        try {
            const settings = {
                theme: generalTheme?.value || 'dark',
                language: generalLanguage?.value || 'en',
                default_approval_mode: generalApprovalMode?.value || 'suggest',
                autosave_interval: parseInt(generalAutosave?.value) || 30
            };
            await apiFetch('/api/settings/general', { method: 'POST', body: JSON.stringify(settings) });
            alert('General settings saved');
        } catch (e) {
            console.error('Error saving general settings:', e);
            alert('Failed to save general settings');
        }
    };
}

// ===== PROJECT SETTINGS =====
function renderProjectSettings() {
    if (!projectModelSelection) return;
    projectModelSelection.innerHTML = '';
    const select = document.createElement('select');
    select.className = 'model-select';
    const defaultOpt = document.createElement('option');
    defaultOpt.value = '';
    defaultOpt.textContent = 'Use global default';
    select.appendChild(defaultOpt);
    customModels.forEach(model => {
        const opt = document.createElement('option');
        opt.value = model.nickname || model.model_name || '';
        opt.textContent = model.nickname ? model.nickname + ' (' + model.model_name + ')' : model.model_name;
        select.appendChild(opt);
    });
    projectModelSelection.appendChild(select);
    if (projectTopicsSelection) {
        projectTopicsSelection.innerHTML = '';
        customTopics.forEach(topic => {
            const label = document.createElement('label');
            label.className = 'topic-checkbox-label';
            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.value = topic.id;
            label.append(cb, document.createTextNode(' ' + topic.name));
            projectTopicsSelection.appendChild(label);
        });
        if (customTopics.length === 0) {
            projectTopicsSelection.innerHTML = '<span class="empty-hint">No topics configured.</span>';
        }
    }
}

async function loadProjectSettings() {
    if (!projectPath) return;
    try {
        const res = await apiFetch('/api/settings/project?project_path=' + encodeURIComponent(projectPath));
        if (projectNameInput) projectNameInput.value = res.project_name || '';
        if (projectDescription) projectDescription.value = res.description || '';
        if (projectLanguage) projectLanguage.value = res.language || 'gdscript';
        if (projectModelSelection) {
            const select = projectModelSelection.querySelector('select');
            if (select && res.default_model) select.value = res.default_model;
        }
        if (projectIgnorePatterns) projectIgnorePatterns.value = (res.ignore_patterns || []).join('\n');
        if (projectSystemPromptPrefix) projectSystemPromptPrefix.value = res.system_prompt_prefix || '';
    } catch (e) {
        console.error('Error loading project settings:', e);
    }
}

if (saveProjectSettingsBtn) {
    saveProjectSettingsBtn.onclick = async () => {
        if (!projectPath) {
            alert('Open a project first.');
            return;
        }
        try {
            const modelSelect = projectModelSelection?.querySelector('select');
            const topicCheckboxes = projectTopicsSelection?.querySelectorAll('input[type="checkbox"]:checked');
            const settings = {
                project_name: projectNameInput?.value.trim() || '',
                description: projectDescription?.value.trim() || '',
                language: projectLanguage?.value || 'gdscript',
                default_model: modelSelect?.value || '',
                default_topics: topicCheckboxes ? Array.from(topicCheckboxes).map(cb => cb.value) : [],
                ignore_patterns: (projectIgnorePatterns?.value || '').split('\n').map(s => s.trim()).filter(Boolean),
                system_prompt_prefix: projectSystemPromptPrefix?.value || ''
            };
            await apiFetch('/api/settings/project?project_path=' + encodeURIComponent(projectPath), {
                method: 'POST',
                body: JSON.stringify(settings)
            });
            alert('Project settings saved');
        } catch (e) {
            console.error('Error saving project settings:', e);
            alert('Failed to save project settings');
        }
    };
}

// ===== SESSION SETTINGS PANEL =====
function renderSessionSettings(sessionData) {
    if (sessionModelSelection) {
        sessionModelSelection.innerHTML = '';
        const select = document.createElement('select');
        select.className = 'model-select';
        const useDefault = document.createElement('option');
        useDefault.value = '';
        useDefault.textContent = 'Use project default';
        select.appendChild(useDefault);
        customModels.forEach(m => {
            const opt = document.createElement('option');
            opt.value = m.nickname || m.model_name;
            opt.textContent = m.nickname ? m.nickname + ' (' + m.model_name + ')' : m.model_name;
            select.appendChild(opt);
        });
        if (sessionData && sessionData.defaultModel) select.value = sessionData.defaultModel;
        sessionModelSelection.appendChild(select);
    }
    if (sessionTopicsSelection) {
        sessionTopicsSelection.innerHTML = '';
        const selected = new Set((sessionData && sessionData.topics) || []);
        customTopics.forEach(topic => {
            const label = document.createElement('label');
            label.className = 'topic-checkbox-label';
            const cb = document.createElement('input');
            cb.type = 'checkbox';
            cb.value = topic.id;
            cb.checked = selected.has(topic.id);
            label.append(cb, document.createTextNode(' ' + topic.name));
            sessionTopicsSelection.appendChild(label);
        });
        if (!customTopics.length) {
            sessionTopicsSelection.innerHTML = '<span class="empty-hint">No topics configured.</span>';
        }
    }
}

if (saveSessionSettingsBtn) saveSessionSettingsBtn.addEventListener('click', async () => {
    if (!activeSessionId || !projectPath) { alert('No active session'); return; }
    try {
        const modelSelect = sessionModelSelection && sessionModelSelection.querySelector('select');
        const topicCbs = sessionTopicsSelection && sessionTopicsSelection.querySelectorAll('input[type="checkbox"]:checked');
        const body = {
            name: sessionNameInput?.value.trim() || undefined,
            defaultModel: modelSelect?.value || undefined,
            topics: topicCbs ? Array.from(topicCbs).map(cb => cb.value) : [],
            system_prompt: sessionSystemPrompt?.value || '',
            approval_mode: sessionApprovalMode?.value || 'suggest',
            temperature: parseFloat(sessionTemperature?.value) || 0.7,
            max_tokens: parseInt(sessionMaxTokens?.value) || 4096
        };
        await apiFetch('/api/sessions/' + activeSessionId + '?project_path=' + encodeURIComponent(projectPath), {
            method: 'PATCH',
            body: JSON.stringify(body)
        });
        await loadSavedSessions();
        alert('Session settings saved');
    } catch (e) {
        console.error('Error saving session settings:', e);
        alert('Failed to save session settings');
    }
});

// ===== LOAD ALL SETTINGS =====
async function loadAllSettings() {
    await Promise.all([
        loadSettings(),
        loadGeneralSettings(),
        loadTopics(),
        loadProjectSettings()
    ]);
}

async function loadTopics() {
    try {
        const res = await apiFetch('/api/settings/topics');
        customTopics = res.topics || [];
        renderTopicSettings(customTopics);
        renderSessionSettings();
        renderProjectSettings();
    } catch (e) {
        console.error('Error loading topics:', e);
    }
}

// ===== SESSION CONTEXT MENU =====
function showSessionContextMenu(sessionId, x, y) {
    contextMenuSessionId = sessionId;
    if (sessionContextMenu) {
        sessionContextMenu.style.display = 'block';
        sessionContextMenu.style.left = x + 'px';
        sessionContextMenu.style.top = y + 'px';
    }
}
document.addEventListener('click', () => {
    if (sessionContextMenu) sessionContextMenu.style.display = 'none';
});
document.getElementById('ctx-session-settings')?.addEventListener('click', async () => {
    if (contextMenuSessionId) {
        await loadSessionMessages(contextMenuSessionId);
        await loadAllSettings();
        openModal(settingsModal);
        document.querySelector('.settings-tab[data-tab="session"]')?.click();
    }
    sessionContextMenu.style.display = 'none';
});
document.getElementById('ctx-session-rename')?.addEventListener('click', () => {
    if (contextMenuSessionId) {
        const session = sessionTabs.find(s => s.id === contextMenuSessionId);
        if (session) {
            const newName = prompt('Rename session:', session.name);
            if (newName && newName.trim()) {
                session.name = newName.trim();
                apiFetch('/api/sessions/' + contextMenuSessionId + '?project_path=' + encodeURIComponent(projectPath || ''), {
                    method: 'PATCH',
                    body: JSON.stringify({ name: session.name })
                });
                renderSessionTabs();
            }
        }
    }
    sessionContextMenu.style.display = 'none';
});
document.getElementById('ctx-session-duplicate')?.addEventListener('click', async () => {
    if (contextMenuSessionId) {
        try {
            const res = await apiFetch('/api/sessions/' + contextMenuSessionId + '?project_path=' + encodeURIComponent(projectPath || ''));
            const dupData = Object.assign({}, res, { name: (res.name || 'Session') + ' (copy)' });
            delete dupData.session_id;
            const importRes = await apiFetch('/api/sessions/import', {
                method: 'POST',
                body: JSON.stringify({ project_path: projectPath, session_data: dupData })
            });
            await loadSavedSessions();
            await loadSessionMessages(importRes.session_id);
        } catch (e) {
            console.error('Error duplicating session:', e);
            alert('Failed to duplicate session');
        }
    }
    sessionContextMenu.style.display = 'none';
});
document.getElementById('ctx-session-export')?.addEventListener('click', () => {
    if (contextMenuSessionId) {
        exportSessionBtn?.click();
    }
    sessionContextMenu.style.display = 'none';
});
document.getElementById('ctx-session-delete')?.addEventListener('click', async () => {
    if (contextMenuSessionId) {
        if (confirm('Delete this session?')) {
            try {
                await fetch('/api/sessions/' + contextMenuSessionId + '?project_path=' + encodeURIComponent(projectPath || ''), {
                    method: 'DELETE'
                });
                await loadSavedSessions();
                if (activeSessionId === contextMenuSessionId) {
                    chatMessages.innerHTML = '';
                }
            } catch (e) {
                console.error('Error deleting session:', e);
            }
        }
    }
    sessionContextMenu.style.display = 'none';
});
savedSessionsList.addEventListener('contextmenu', (e) => {
    const item = e.target.closest('.saved-session-item');
    if (item) {
        e.preventDefault();
        const sessionNameSpan = item.querySelector('.session-name');
        if (sessionNameSpan) {
            const name = sessionNameSpan.textContent;
            const found = sessionTabs.find(s => s.name === name);
            if (found) {
                showSessionContextMenu(found.id, e.clientX, e.clientY);
            }
        }
    }
});

// Open JSON session handler — placeholder section retained for temp_update_script.py marker compatibility.
// (JSON import wiring is done above via #open-json-session / #import-json-session-btn / #json-import-input.)

// ===== APPLY CODE BUTTON DELEGATION =====
if (chatMessages) chatMessages.addEventListener('click', async (e) => {
    const btn = e.target.closest('.apply-button');
    if (!btn) return;
    const block = btn.closest('.code-block');
    const codeEl = block && block.querySelector('code');
    const code = codeEl ? codeEl.textContent : '';
    const language = btn.dataset.language || 'text';
    const filePath = prompt('Apply this code to which file path?');
    if (!filePath) return;
    try {
        await apiFetch('/api/apply-code', {
            method: 'POST',
            body: JSON.stringify({ file_path: filePath, code, language })
        });
        alert('Code applied. Snapshot created.');
    } catch (err) {
        console.error('Error applying code:', err);
        alert('Failed to apply code');
    }
});

// ===== SPLITTER =====
if (splitter && sidebar) {
    let dragging = false;
    splitter.addEventListener('mousedown', (e) => {
        dragging = true;
        document.body.style.cursor = 'col-resize';
        e.preventDefault();
    });
    document.addEventListener('mousemove', (e) => {
        if (!dragging) return;
        const w = Math.max(180, Math.min(600, e.clientX));
        sidebar.style.width = w + 'px';
    });
    document.addEventListener('mouseup', () => {
        if (dragging) {
            dragging = false;
            document.body.style.cursor = '';
        }
    });
}

// ===== BOOT =====
document.addEventListener('DOMContentLoaded', async () => {
    await loadRecentProjects();
    await loadSettings();
    openModal(welcomeScreen);
});

// If DOM is already loaded by the time this script runs, trigger init manually.
if (document.readyState === 'interactive' || document.readyState === 'complete') {
    loadRecentProjects();
    loadSettings();
    openModal(welcomeScreen);
}
