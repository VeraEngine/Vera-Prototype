const sessionId = window.location.pathname.split('/').pop();
const sessionPath = `/api/verifications/${sessionId}/session`;
const completePath = `/api/verifications/${sessionId}/complete`;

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
};

let redirectTo = null;
let mediaStream = null;
let modelReady = false;

initialize().catch((error) => setPendingState('Session unavailable', error.message, true));

async function initialize() {
  await loadSession();
  bindEvents();
  try {
    await loadModels();
    modelReady = true;
    els.cameraHint.textContent = 'Camera is ready for browser-side age estimation.';
  } catch (error) {
    els.cameraHint.textContent = 'face-api.js models were not reachable, so age estimation will use a conservative demo fallback.';
  }
}

function bindEvents() {
  document.querySelector('[data-action="digital-id"]').addEventListener('click', () => {
    completeVerification('digital_id', '18_plus', 'Prototype digital identity hand-off');
  });

  document.querySelector('[data-action="start-camera"]').addEventListener('click', startCamera);
  document.querySelector('[data-action="estimate-age"]').addEventListener('click', estimateAge);

  document.querySelectorAll('[data-hard-group]').forEach((button) => {
    button.addEventListener('click', () => {
      completeVerification('hard_id_check', button.dataset.hardGroup, 'Prototype manual hard ID review');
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

  els.clientName.textContent = session.client_name;
  els.policyName.textContent = session.policy.replaceAll('_', ' ');
  els.sessionStatus.textContent = session.status;
  els.expiresAt.textContent = new Date(session.expires_at).toLocaleString();

  if (session.status === 'completed' || session.status === 'exchanged') {
    setPendingState('Already verified', 'This session has already been completed.', false);
  }
}

async function startCamera() {
  if (mediaStream) {
    return;
  }

  try {
    mediaStream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: 'user' }, audio: false });
    els.camera.srcObject = mediaStream;
    await els.camera.play();
    els.cameraHint.textContent = 'Live camera ready. Run age estimation when you are centered in frame.';
  } catch (error) {
    els.cameraHint.textContent = 'Camera access was denied or unavailable.';
  }
}

async function estimateAge() {
  if (!mediaStream) {
    await startCamera();
  }

  let ageGroup = '16_17';
  let evidence = 'Demo fallback estimate';

  if (modelReady) {
    const detection = await faceapi
      .detectSingleFace(els.camera, new faceapi.TinyFaceDetectorOptions())
      .withAgeAndGender();

    if (!detection) {
      setPendingState('No face detected', 'Center your face in frame and try again.', true);
      return;
    }

    ageGroup = mapAgeToGroup(detection.age);
    evidence = `Browser-side estimate ${Math.round(detection.age)}`;
    els.cameraHint.textContent = `Estimated age ${Math.round(detection.age)}. Preparing ${ageGroup}.`;
  }

  await completeVerification('age_estimation', ageGroup, evidence);
}

async function completeVerification(method, ageGroup, evidence) {
  setPendingState('Submitting verification', 'Creating the one-time callback code now.', false);

  const response = await fetch(completePath, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ method, age_group: ageGroup, evidence }),
  });
  const payload = await response.json();

  if (!response.ok) {
    setPendingState('Verification failed', payload.detail || 'Unable to complete verification.', true);
    return;
  }

  redirectTo = payload.redirect_to;
  els.sessionStatus.textContent = 'completed';
  els.continueButton.disabled = false;
  els.resultBox.className = 'result-box complete';
  els.resultTitle.textContent = `Verified as ${humanizeAgeGroup(ageGroup)}`;
  els.resultText.textContent = `Method: ${humanizeMethod(method)}. Continue to send the one-time code back to the relying site.`;
}

async function loadModels() {
  const modelBase = 'https://cdn.jsdelivr.net/npm/@vladmandic/face-api/model/';
  await faceapi.nets.tinyFaceDetector.loadFromUri(modelBase);
  await faceapi.nets.ageGenderNet.loadFromUri(modelBase);
}

function mapAgeToGroup(age) {
  if (age < 13) return 'under_13';
  if (age < 16) return '13_15';
  if (age < 18) return '16_17';
  return '18_plus';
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
    digital_id: 'Digital ID',
    age_estimation: 'Age estimation',
    hard_id_check: 'Hard ID check',
  }[method] || method;
}

function setPendingState(title, text, warning) {
  els.resultBox.className = warning ? 'result-box warning' : 'result-box pending';
  els.resultTitle.textContent = title;
  els.resultText.textContent = text;
}
