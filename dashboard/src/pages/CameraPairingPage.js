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

function matchesCamera({ operation_id, comparison, binding, expires_at }) {
  return typeof operation_id === 'string' && operation_id.length > 0
    && typeof comparison === 'string' && /^[A-F0-9]{6}$/.test(comparison)
    && Number.isSafeInteger(expires_at)
    && Number.isSafeInteger(binding?.hw_id) && binding.hw_id > 0
    && ['real', 'sitl'].includes(binding.runtime_mode)
    && window.location.protocol === 'https:' && binding.camera_origin === window.location.origin
    && binding.station_origin?.startsWith('https://')
    && new URL(binding.station_origin).origin === binding.station_origin;
}

function CameraReview() {
  const [{ phase, pending }, setReview] = useState({ phase: 'loading' });

  useEffect(() => {
    if (phase !== 'loading') return undefined;
    const controller = new AbortController();
    apiFetchJson(endpoints.cameraPairing, { cache: 'no-store', signal: controller.signal })
      .then(({ pending: request }) => {
        if (controller.signal.aborted) return;
        if (request === null) setReview({ phase: 'empty' });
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
  if (!pending) {
    const complete = phase === 'approved' || phase === 'declined';
    return (
      <>
        <Alert role="status" severity={phase === 'approved' ? 'success' : 'info'}>{messages[phase]}</Alert>
        {!complete && <Button onClick={() => setReview({ phase: 'loading' })}>Check again</Button>}
      </>
    );
  }

  const { station_origin, camera_origin, hw_id, runtime_mode } = pending.binding;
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
      <Box component="dl" sx={{ overflowWrap: 'anywhere' }}>
        <Typography component="dt" variant="caption" color="text.secondary">MDS station</Typography>
        <Typography component="dd" fontWeight={500}>{station_origin}</Typography>
        <Typography component="dt" variant="caption" color="text.secondary" sx={{ mt: 1 }}>PixEagle camera</Typography>
        <Typography component="dd">{camera_origin}</Typography>
      </Box>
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
