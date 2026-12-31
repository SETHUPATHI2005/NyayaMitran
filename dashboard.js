function clearLocalAccount() {
  sessionStorage.removeItem('nyayamithra_access_token');
  localStorage.removeItem('nyayamithra_user');
}

function clearLegacyAccountCache() {
  try {
    const user = JSON.parse(localStorage.getItem('nyayamithra_user') || 'null');
    const email = String(user?.email || '').trim().toLowerCase();
    if (email) localStorage.removeItem(`nyayamithra_chat_sessions_${email}`);
  } catch {
    localStorage.removeItem('nyayamithra_user');
  }
}

function showAccountStatus(message, isError = false) {
  const status = document.getElementById('accountStatus');
  if (!status) return;
  status.textContent = message;
  status.style.color = isError ? '#f87171' : '';
}

function renderConversations(conversations) {
  const container = document.getElementById('recentConversations');
  if (!container) return;
  container.replaceChildren();

  if (!conversations.length) {
    container.textContent = 'No saved conversations yet. Start with Ask Legal Question.';
    return;
  }

  conversations.forEach((conversation) => {
    const link = document.createElement('a');
    link.className = 'recent-conversation';
    link.href = `chat.html?conversation=${encodeURIComponent(conversation.id)}`;

    const title = document.createElement('strong');
    title.textContent = conversation.title || 'New conversation';

    const date = document.createElement('time');
    date.dateTime = new Date(conversation.updatedAt).toISOString();
    date.textContent = new Date(conversation.updatedAt).toLocaleDateString('en-IN');

    link.append(title, date);
    container.appendChild(link);
  });
}

async function loadDashboard() {
  const token = sessionStorage.getItem('nyayamithra_access_token');
  if (!token) {
    window.location.href = 'login.html';
    return;
  }

  try {
    const response = await window.nyayaFetch('/api/auth/me');
    if (response.status === 401) {
      clearLocalAccount();
      window.location.href = 'login.html';
      return;
    }
    if (!response.ok) throw new Error('Unable to load your account. Please try again.');

    const data = await response.json();
    const user = data.user;
    localStorage.setItem('nyayamithra_user', JSON.stringify(user));
    document.getElementById('welcomeName').textContent = `Welcome, ${user.full_name || 'User'}`;
    document.getElementById('welcomeEmail').textContent = user.email;
    document.getElementById('metaName').textContent = user.full_name || '-';
    document.getElementById('metaEmail').textContent = user.email || '-';
    const consentPanel = document.getElementById('dataConsentPanel');
    if (consentPanel) consentPanel.hidden = Boolean(data.data_consent);

    const conversationsResponse = await window.nyayaFetch('/api/conversations');
    if (conversationsResponse.status === 401) {
      clearLocalAccount();
      window.location.href = 'login.html';
      return;
    }
    if (!conversationsResponse.ok) {
      throw new Error('Your profile loaded, but saved conversations are unavailable.');
    }
    const conversations = await conversationsResponse.json();
    renderConversations(conversations.conversations || []);
  } catch (error) {
    showAccountStatus(error instanceof Error ? error.message : 'Unable to load your account.', true);
  }
}

document.getElementById('acceptDataConsentBtn')?.addEventListener('click', async () => {
  const checkbox = document.getElementById('dataConsentCheckbox');
  if (!checkbox.checked) {
    showAccountStatus('Confirm that you agree before enabling saved history.', true);
    return;
  }
  try {
    const response = await window.nyayaFetch('/api/auth/data-consent', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ data_consent: true }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Could not enable saved history.');
    document.getElementById('dataConsentPanel').hidden = true;
    showAccountStatus('Saved conversation history is enabled.');
  } catch (error) {
    showAccountStatus(error instanceof Error ? error.message : 'Could not enable saved history.', true);
  }
});

document.getElementById('logoutBtn')?.addEventListener('click', async () => {
  try {
    await window.nyayaFetch('/api/auth/logout', { method: 'POST' });
  } catch {
    showAccountStatus('Signed out on this device. The server session will expire automatically.');
  } finally {
    clearLocalAccount();
    window.location.href = 'login.html';
  }
});

document.getElementById('deleteAccountBtn')?.addEventListener('click', async () => {
  if (!window.confirm('Delete your account and permanently remove its saved conversations?')) return;
  const password = window.prompt('Enter your password to confirm account deletion:');
  if (password === null) return;

  try {
    const response = await window.nyayaFetch('/api/auth/account', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ password }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || 'Account deletion failed.');
    clearLegacyAccountCache();
    clearLocalAccount();
    window.location.href = 'index.html';
  } catch (error) {
    showAccountStatus(error instanceof Error ? error.message : 'Account deletion failed.', true);
  }
});

void loadDashboard();
