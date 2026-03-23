const startFlowButton = document.querySelector('#startFlowButton');
const clientNameInput = document.querySelector('#clientNameInput');
const policyInput = document.querySelector('#policyInput');
const sessionSummary = document.querySelector('#sessionSummary');
const verificationLink = document.querySelector('#verificationLink');
const exchangeResult = document.querySelector('#exchangeResult');

startFlowButton.addEventListener('click', createSession);
handleCallback().catch((error) => {
  exchangeResult.textContent = error.message;
});

async function createSession() {
  const callbackUrl = `${window.location.origin}/demo/callback`;
  const state = crypto.randomUUID();

  sessionStorage.setItem('vera-demo-state', state);

  const response = await fetch('/api/verifications', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      client_name: clientNameInput.value,
      policy: policyInput.value,
      redirect_uri: callbackUrl,
      state,
    }),
  });

  const payload = await response.json();
  if (!response.ok) {
    sessionSummary.textContent = payload.detail || 'Unable to create verification session.';
    return;
  }

  sessionSummary.textContent = `Session ${payload.verification_id} created and expires at ${new Date(payload.expires_at).toLocaleString()}.`;
  verificationLink.href = payload.verification_url;
  verificationLink.classList.add('is-visible');
  verificationLink.textContent = 'Open verification page';
  window.location.href = payload.verification_url;
}

async function handleCallback() {
  const url = new URL(window.location.href);
  const code = url.searchParams.get('code');
  const state = url.searchParams.get('state');
  const storedState = sessionStorage.getItem('vera-demo-state');

  if (!code) {
    return;
  }

  if (storedState && state !== storedState) {
    throw new Error('State mismatch while handling Vera callback.');
  }

  exchangeResult.textContent = 'Callback received. Exchanging one-time code now.';

  const response = await fetch('/api/verifications/exchange', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code }),
  });

  const payload = await response.json();
  if (!response.ok) {
    exchangeResult.textContent = payload.detail || 'Exchange failed.';
    return;
  }

  exchangeResult.textContent = `Verified as ${payload.age_group} via ${payload.method}. Evidence: ${payload.evidence || 'none'}.`;
  window.history.replaceState({}, document.title, '/demo/callback');
}
