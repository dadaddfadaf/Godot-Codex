# Script to update web/script.js with new settings functions
import re

with open('web/script.js', 'r', encoding='utf-8') as f:
    content = f.read()

# Find the insertion point
marker = "    chatMessages.innerHTML = '';\n};\n\n// Open JSON session handler"

new_code = """    chatMessages.innerHTML = '';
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
    iconInput.value = topic.icon || '\ud83d\udcdd';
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
        topicsContainer.innerHTML = '<div class=\"empty-models\">No topics configured yet.</div>';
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
                    icon: inputs[3]?.value || '\U0001f4dd'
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
            projectTopicsSelection.innerHTML = '<span class=\"empty-hint\">No topics configured.</span>';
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
        if (projectIgnorePatterns) projectIgnorePatterns.value = (res.ignore_patterns || []).join('\\n');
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
            const topicCheckboxes = projectTopicsSelection?.querySelectorAll('input[type=\"checkbox\"]:checked');
            const settings = {
                project_name: projectNameInput?.value.trim() || '',
                description: projectDescription?.value.trim() || '',
                language: projectLanguage?.value || 'gdscript',
                default_model: modelSelect?.value || '',
                default_topics: topicCheckboxes ? Array.from(topicCheckboxes).map(cb => cb.value) : [],
                ignore_patterns: (projectIgnorePatterns?.value || '').split('\\n').map(s => s.trim()).filter(Boolean),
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
let contextMenuSessionId = null;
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
        document.querySelector('.settings-tab[data-tab=\"session\"]')?.click();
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

// Open JSON session handler"""

if marker in content:
    content = content.replace(marker, new_code, 1)
    with open('web/script.js', 'w', encoding='utf-8') as f:
        f.write(content)
    print('SUCCESS: script.js updated')
else:
    print('ERROR: marker not found')
    print('Last 300 chars:')
    print(repr(content[-300:]))
