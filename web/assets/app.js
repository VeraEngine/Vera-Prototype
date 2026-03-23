const sessionId = window.location.pathname.split('/').pop();
const sessionPath = `/api/verifications/${sessionId}/session`;
const completePath = `/api/verifications/${sessionId}/complete`;
const ageEstimationPath = `/api/verifications/${sessionId}/age-estimation/analyze`;

const els = {
  clientName: document.querySelector('#clientName'),
  policyName: document.querySelector('#policyName'),
  sessionStatus: document.querySelector('#sessionStatus'),
  expiresAt: document.querySelector('#expiresAt'),
  resultBox: document.querySelector('#resultBox'),
  resultTitle: document.querySelector('#resultTitle'),
  resultText: document.querySelector('#resultText'),
  continueButton: document.querySelector('#continueButton'),
  camera: document.querySelector('#camera'),
  cameraHint: document.querySelector('#cameraHint'),
  challengeList: document.querySelector('#challengeList'),
  phoneHandoffPanel: document.querySelector('#phoneHandoffPanel'),
  qrCanvas: document.querySelector('#qrCanvas'),
  phoneLink: document.querySelector('#phoneLink'),
  phoneHandoffNote: document.querySelector('#phoneHandoffNote'),
  usePhoneButton: document.querySelector('#usePhoneButton'),
  pages: document.querySelectorAll('[data-page]'),
  navSteps: document.querySelectorAll('[data-nav-step]'),
};

let redirectTo = null;
let mediaStream = null;
let agePrompts = [];
let ageEstimationAvailable = false;
let hasCompletedSession = false;

initialize().catch((error) => handleInitializationError(error));

async function initialize() {
  bindEvents();
  routeTo('intro');
  await loadSession();
  preparePhoneHandoff();
  routeTo(hasCompletedSession ? 'result' : currentPageForLoadedSession());
}

function bindEvents() {
  document.querySelectorAll('[data-route]').forEach((button) => {
    button.addEventListener('click', () => routeTo(button.dataset.route));
  });

  document.querySelectorAll('[data-nav-step]').forEach((button) => {
    button.addEventListener('click', () => {
      if (!button.disabled) {
        routeTo(button.dataset.navStep);
      }
    });
  });

  document.querySelector('[data-action="complete-wallet"]').addEventListener('click', () => {
    completeVerification('digital_id', '18_plus', 'Mock GOV.UK or EU wallet assertion age_over_18');
  });

  document.querySelector('[data-action="start-camera"]').addEventListener('click', startCamera);
  document.querySelector('[data-action="estimate-age"]').addEventListener('click', runAgeChallenge);
  document.querySelector('[data-action="show-phone-handoff"]').addEventListener('click', () => {
    els.phoneHandoffPanel.hidden = false;
  });

  document.querySelectorAll('[data-hard-group]').forEach((button) => {
    button.addEventListener('click', () => {
      completeVerification('hard_id_check', button.dataset.hardGroup, 'Mock manual ID review approval');
    });
  });

  els.continueButton.addEventListener('click', () => {
    if (redirectTo) {
      window.location.href = redirectTo;
    }
  });
}

async function loadSession() {
  const response = await fetch(sessionPath);
  const session = await response.json();

  if (!response.ok) {
    throw new Error(session.detail || 'Unable to load session.');
  }

  agePrompts = session.age_estimation_prompts || [];
  ageEstimationAvailable = session.age_estimation_available;

  els.clientName.textContent = session.client_name;
  els.policyName.textContent = session.policy.replaceAll('_', ' ');
  els.sessionStatus.textContent = session.status;
  els.expiresAt.textContent = new Date(session.expires_at).toLocaleString();
  els.challengeList.innerHTML = agePrompts.map((prompt) => `<li>${humanizePrompt(prompt)}</li>`).join('');
  els.cameraHint.textContent = ageEstimationAvailable
    ? 'Server-side age model detected. Start the camera when you are ready.'
    : 'Server-side liveness is ready. This prototype still needs a local age model to return a final age result.';

  if (session.status === 'completed' || session.status === 'exchanged') {
    hasCompletedSession = true;
    showResult('Already verified', 'This session has already been completed.', 'complete');
  }
}

function routeTo(pageName) {
  els.pages.forEach((page) => {
    page.classList.toggle('is-active', page.dataset.page === pageName);
  });

  els.navSteps.forEach((step) => {
    step.classList.toggle('is-active', step.dataset.navStep === pageName);
  });
}

function currentPageForLoadedSession() {
  return hasCompletedSession ? 'result' : 'intro';
}

function preparePhoneHandoff() {
  const isMobile = window.matchMedia('(max-width: 900px)').matches || /Android|iPhone|iPad|iPod/i.test(navigator.userAgent);
  const isLocalhost = ['localhost', '127.0.0.1'].includes(window.location.hostname);
  els.usePhoneButton.hidden = isMobile;
  els.phoneLink.href = window.location.href;
  els.phoneLink.textContent = window.location.href;
  els.phoneHandoffNote.textContent = isLocalhost
    ? "This link uses localhost, so your phone cannot open it directly. Use your computer's LAN IP instead, for example http://192.168.x.x:8000."
    : '';

  if (!window.QRCode) {
    els.phoneHandoffNote.textContent = `${els.phoneHandoffNote.textContent} QR generation did not load on this page, so only the plain link is available.`.trim();
    return;
  }

  if (isMobile) {
    return;
  }

  window.QRCode.toCanvas(els.qrCanvas, window.location.href, {
    width: 172,
    margin: 1,
    color: {
      dark: '#11342f',
      light: '#f7f3ea',
    },
  }, (error) => {
    if (error) {
      els.phoneHandoffNote.textContent = `${els.phoneHandoffNote.textContent} QR generation failed in the browser, so only the plain link is available.`.trim();
    }
  });
}

async function startCamera() {
  if (mediaStream) {
    return;
  }

  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: false });
    els.camera.srcObject = mediaStream;
    await els.camera.play();
    els.cameraHint.textContent = 'Live camera ready. Follow the prompts one by one.';
  } catch (error) {
    els.cameraHint.textContent = 'Camera access was denied or unavailable on this device.';
  }
}

async function runAgeChallenge() {
  routeTo('age-estimation');

  if (!mediaStream) {
    await startCamera();
  }

  if (!mediaStream) {
    showResult('Camera unavailable', 'A live camera is required for the age-estimation flow.', 'warning');
    return;
  }

  showResult('Running liveness challenge', 'Capturing guided frames for backend analysis.', 'pending');
  const frames = [];

  for (const prompt of agePrompts) {
    els.cameraHint.textContent = `Prompt: ${humanizePrompt(prompt)}.`;
    await wait(1200);
    frames.push({ prompt, image_data: captureFrame() });
  }

  const response = await fetch(ageEstimationPath, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ frames }),
  });
  const payload = await response.json();

  routeTo('result');

  if (!response.ok) {
    showResult('Analysis failed', payload.detail || 'The challenge could not be analyzed.', 'warning');
    return;
  }

  if (payload.analysis_status === 'failed') {
    showResult('Liveness challenge failed', payload.detail, 'warning');
    return;
  }

  if (payload.analysis_status === 'unavailable') {
    showResult('Liveness passed', payload.detail, 'pending');
    return;
  }

  showResult('Age estimation complete', payload.detail, 'complete');
}

function captureFrame() {
  const canvas = document.createElement('canvas');
  canvas.width = els.camera.videoWidth;
  canvas.height = els.camera.videoHeight;
  const ctx = canvas.getContext('2d');
  ctx.drawImage(els.camera, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL('image/jpeg', 0.92);
}

async function completeVerification(method, ageGroup, evidence) {
  routeTo('result');
  showResult('Submitting verification', 'Creating the one-time callback code now.', 'pending');

  const response = await fetch(completePath, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ method, age_group: ageGroup, evidence }),
  });
  const payload = await response.json();

  if (!response.ok) {
    showResult('Verification failed', payload.detail || 'Unable to complete verification.', 'warning');
    return;
  }

  redirectTo = payload.redirect_to;
  els.sessionStatus.textContent = 'completed';
  els.continueButton.disabled = false;
  document.querySelector('[data-nav-step="result"]').disabled = false;
  showResult(`Verified as ${humanizeAgeGroup(ageGroup)}`, `Method: ${humanizeMethod(method)}. Continue to send the one-time code back to the relying site.`, 'complete');
}

function showResult(title, text, tone) {
  els.resultTitle.textContent = title;
  els.resultText.textContent = text;
  els.resultBox.className = `result-banner ${tone}`;
  els.resultBox.innerHTML = `<span>${toneLabel(tone)}</span>`;
  document.querySelector('[data-nav-step="result"]').disabled = false;
}

function handleInitializationError(error) {
  els.clientName.textContent = 'Unavailable';
  els.policyName.textContent = 'Unavailable';
  els.sessionStatus.textContent = 'Error';
  els.expiresAt.textContent = 'Unavailable';
  routeTo('result');
  showResult('Session unavailable', error.message || 'The verification session could not be loaded.', 'warning');
}

function toneLabel(tone) {
  return {
    pending: 'Session in progress',
    warning: 'Needs attention',
    complete: 'Ready to return',
  }[tone] || 'Session update';
}

function humanizePrompt(prompt) {
  return {
    center_face: 'Look straight into the camera',
    turn_face_left: 'Turn your face to the left',
    turn_face_right: 'Turn your face to the right',
    move_closer: 'Move a little closer to the camera',
  }[prompt] || prompt;
}

function humanizeAgeGroup(group) {
  return {
    under_13: 'Under 13',
    '13_15': '13-15',
    '16_17': '16-17',
    '18_plus': '18+',
  }[group] || group;
}

function humanizeMethod(method) {
  return {
    digital_id: 'GovUK / EU Wallet',
    age_estimation: 'Age estimation',
    hard_id_check: 'ID check',
  }[method] || method;
}

function wait(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}
