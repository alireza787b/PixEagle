import React, { useEffect, useState } from 'react';
import { Alert, Box, Button, Paper, Stack, Typography } from '@mui/material';
import VideocamOutlinedIcon from '@mui/icons-material/VideocamOutlined';
import { useAuthSession } from '../context/AuthSessionContext';
import { apiFetchJson } from '../services/apiClient';
import { endpoints } from '../services/apiEndpoints';

const messages = {
  empty: 'No pending request. Start a camera connection in MDS.',
  expired: 'This request expired. Start a new connection in MDS.',
  mismatch: 'This request does not match this camera. Check the aircraft and reopen PixEagle from MDS.',
  unavailable: 'Could not load the request. Check the connection and try again.',
  uncertain: 'Could not confirm your decision. Check the connection status in MDS.',
  approved: 'Camera access approved. Return to MDS to finish connecting.',
  declined: 'Request declined. You can close this tab.',
};

function matchesInstallation({ operation_id, binding }) {
  return typeof operation_id === 'string' && operation_id.length > 0
    && Number.isSafeInteger(binding?.hw_id) && binding.hw_id > 0
    && ['real', 'sitl'].includes(binding.runtime_mode)
    && window.location.protocol === 'https:'
    && [binding.station_origin, binding.camera_origin].every(
      (origin) => origin?.startsWith('https://') && new URL(origin).origin === origin
    );
}

function matchesCamera(request) {
  return matchesInstallation(request) && request.binding.camera_origin === window.location.origin
    && typeof request.comparison === 'string' && /^[A-F0-9]{6}$/.test(request.comparison)
    && Number.isSafeInteger(request.expires_at);
}

function StationAddresses({ binding }) {
  return (
    <Box component="dl" sx={{ overflowWrap: 'anywhere' }}>
      <Typography component="dt" variant="caption" color="text.secondary">MDS station</Typography>
      <Typography component="dd" fontWeight={500}>{binding.station_origin}</Typography>
      <Typography component="dt" variant="caption" color="text.secondary" sx={{ mt: 1 }}>PixEagle camera</Typography>
      <Typography component="dd">{binding.camera_origin}</Typography>
    </Box>
  );
}

function ApprovedStation({ approval, checkAgain }) {
  const [phase, setPhase] = useState('review');
  const { hw_id, runtime_mode } = approval.binding;
  const remove = async () => {
    if (phase !== 'confirm') return;
    setPhase('saving');
    try {
      const result = await apiFetchJson(endpoints.cameraPairing, {
        method: 'POST', body: JSON.stringify({ remove: approval }),
      });
      const confirmed = result?.operation_id === approval.operation_id
        && result.state === 'revoked' && result.revision === approval.revision + 1;
      setPhase(confirmed ? 'removed' : 'uncertain');
    } catch (error) {
      setPhase(error.response?.status === 409 ? 'changed' : 'uncertain');
    }
  };

  if (phase === 'removed') {
    return <Alert role="status" severity="success">Station access removed. Start a new connection in MDS.</Alert>;
  }
  if (phase === 'changed' || phase === 'uncertain') {
    return (
      <>
        <Alert severity="warning">
          {phase === 'changed' ? 'Camera access changed.' : 'Could not confirm removal.'} Check the current approval.
        </Alert>
        <Button onClick={checkAgain}>Check again</Button>
      </>
    );
  }
  return (
    <>
      <Typography fontWeight={600}>H{hw_id} · {runtime_mode.toUpperCase()} · Approved station</Typography>
      <StationAddresses binding={approval.binding} />
      {phase === 'review' ? (
        <>
          <Typography variant="body2">
            Disconnect in MDS first. If you lost access to that station, remove it here.
          </Typography>
          <Button color="error" onClick={() => setPhase('confirm')}>Remove station</Button>
        </>
      ) : (
        <>
          <Alert severity="warning">
            Remove this station’s access? Its preview and Viewer sessions will end. Local tracking can continue.
          </Alert>
          <Stack direction="row" spacing={1} justifyContent="flex-end">
            <Button disabled={phase === 'saving'} onClick={() => setPhase('review')}>Back</Button>
            <Button variant="contained" color="error" disabled={phase === 'saving'} onClick={remove}>
              Remove access
            </Button>
          </Stack>
        </>
      )}
    </>
  );
}

function CameraReview() {
  const [{ phase, pending, approved }, setReview] = useState({ phase: 'loading' });

  useEffect(() => {
    if (phase !== 'loading') return undefined;
    const controller = new AbortController();
    apiFetchJson(endpoints.cameraPairing, { cache: 'no-store', signal: controller.signal })
      .then(({ pending: request, approved: current }) => {
        if (controller.signal.aborted) return;
        if (request === null && current) {
          if (matchesInstallation(current) && Number.isSafeInteger(current.revision) && current.revision > 0) {
            setReview({ phase: 'station', approved: current });
          } else setReview({ phase: 'mismatch' });
        } else if (request === null) setReview({ phase: 'empty' });
        else if (!matchesCamera(request)) setReview({ phase: 'mismatch' });
        else if (request.expires_at * 1000 <= Date.now()) setReview({ phase: 'expired' });
        else setReview({ phase: 'ready', pending: request });
      })
      .catch(() => {
        if (!controller.signal.aborted) setReview({ phase: 'unavailable' });
      });
    return () => controller.abort();
  }, [phase]);

  useEffect(() => {
    if (phase !== 'ready') return undefined;
    const timer = setTimeout(() => setReview({ phase: 'expired' }), pending.expires_at * 1000 - Date.now());
    return () => clearTimeout(timer);
  }, [phase, pending]);

  const decide = async (accept) => {
    if (phase !== 'ready') return;
    if (pending.expires_at * 1000 <= Date.now()) {
      setReview({ phase: 'expired' });
      return;
    }
    setReview({ phase: 'saving', pending });
    try {
      const result = await apiFetchJson(endpoints.cameraPairing, {
        method: 'POST',
        body: JSON.stringify({ operation_id: pending.operation_id, accept,
          ...(pending.sign_in === true ? { sign_in: true } : {}) }),
      });
      const expected = accept ? 'approved' : 'declined';
      const confirmed = result?.operation_id === pending.operation_id && result.state === expected;
      setReview({ phase: confirmed ? expected : 'uncertain' });
    } catch (error) {
      // A lost response can follow a successful decision. Only retry the read.
      setReview({ phase: error.response?.status === 410 ? 'expired' : 'uncertain' });
    }
  };

  if (phase === 'loading') return <Typography role="status">Checking camera request…</Typography>;
  if (approved) {
    return <ApprovedStation approval={approved} checkAgain={() => setReview({ phase: 'loading' })} />;
  }
  if (!pending) {
    const complete = phase === 'approved' || phase === 'declined';
    return (
      <>
        <Alert role="status" severity={phase === 'approved' ? 'success' : 'info'}>{messages[phase]}</Alert>
        {!complete && <Button onClick={() => setReview({ phase: 'loading' })}>Check again</Button>}
      </>
    );
  }

  const { hw_id, runtime_mode } = pending.binding;
  return (
    <>
      <Box>
        <Typography variant="subtitle1" fontWeight={600}>H{hw_id} · {runtime_mode.toUpperCase()} · View only</Typography>
        <Typography variant="body2" color="text.secondary">
          This approval shares the camera feed. Aircraft controls stay unchanged.
        </Typography>
        {pending.sign_in === true && (
          <Typography variant="body2" color="text.secondary">
            Signed-in MDS users can also open PixEagle as Viewers. Viewer access includes downloading
            available recordings and model files.
          </Typography>
        )}
      </Box>
      <StationAddresses binding={pending.binding} />
      <Box sx={{ bgcolor: 'action.hover', p: 2, borderRadius: 1, textAlign: 'center' }}>
        <Typography variant="body2">Allow only if this code matches the one in MDS.</Typography>
        <Typography component="p" variant="h4" sx={{ mt: 1, fontFamily: 'monospace', letterSpacing: '.12em' }}>
          {pending.comparison}
        </Typography>
      </Box>
      <Stack direction="row" spacing={1} justifyContent="flex-end">
        <Button disabled={phase === 'saving'} onClick={() => decide(false)}>Decline</Button>
        <Button variant="contained" disabled={phase === 'saving'} onClick={() => decide(true)}>Allow camera</Button>
      </Stack>
    </>
  );
}

export default function CameraPairingPage() {
  const { authenticated, usesBrowserSession, principal, logoutPending } = useAuthSession();
  const canReview = usesBrowserSession && authenticated && principal?.role === 'admin' && !logoutPending;
  return (
    <Box sx={{ p: { xs: 1.5, sm: 3 }, display: 'flex', justifyContent: 'center' }}>
      <Paper variant="outlined" sx={{ width: '100%', maxWidth: 480, p: { xs: 2, sm: 3 } }}>
        <Stack spacing={2}>
          <Stack direction="row" spacing={1} alignItems="center">
            <VideocamOutlinedIcon color="primary" />
            <Typography variant="h6" component="h1">MDS camera access</Typography>
          </Stack>
          {canReview ? <CameraReview key={principal.subject} /> : (
            <Alert severity="info">Sign in as a PixEagle administrator to review camera access.</Alert>
          )}
        </Stack>
      </Paper>
    </Box>
  );
}
