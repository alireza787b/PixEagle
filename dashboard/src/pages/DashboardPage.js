// dashboard/src/pages/DashboardPage.js
import React, { useState, useEffect, useCallback, useRef } from 'react';
import {
  Container, Typography, CircularProgress, Box, Grid, Snackbar, Alert,
  FormControl, InputLabel, Select, MenuItem, IconButton, Tooltip,
  Accordion, AccordionDetails, AccordionSummary, Divider, Paper, Stack,
} from '@mui/material';
import { ExpandMore, TrackChanges, Settings as SettingsIcon } from '@mui/icons-material';

import GimbalControlPanel from '../components/GimbalControlPanel';
import useGimbalControl from '../hooks/useGimbalControl';
import ActionButtons from '../components/ActionButtons';
import BoundingBoxDrawer from '../components/BoundingBoxDrawer';
import FollowerStatusCard from '../components/FollowerStatusCard';
import TrackerStatusCard from '../components/TrackerStatusCard';
import TrackerSelector from '../components/TrackerSelector';
import ModelQuickControl from '../components/ModelQuickControl';
import FollowerQuickControl from '../components/FollowerQuickControl';
import FollowerSessionControls from '../components/FollowerSessionControls';
import StreamingStats from '../components/StreamingStats';
import CircuitBreakerStatusCard from '../components/CircuitBreakerStatusCard';
import OSDToggle from '../components/OSDToggle';
import SafetyConfigCard from '../components/SafetyConfigCard';
import StreamingStatusIndicator from '../components/StreamingStatusIndicator';
import OperationalStatusBar from '../components/OperationalStatusBar';
import QuickConfigDrawer from '../components/QuickConfigDrawer';
import RecordingQuickControl from '../components/RecordingQuickControl';
import RecordingIndicator from '../components/RecordingIndicator';

import { videoFeed, endpoints } from '../services/apiEndpoints';
import { buildActionRequest, followingStartFailureMessage } from '../services/actionRequests';
import { apiFetch, apiFetchJson, getMediaElementCrossOrigin } from '../services/apiClient';
import {
  useCircuitBreakerStatus,
  useTrackerStatus,
  useFollowerStatus,
  useFollowingTelemetry,
  useSmartModeStatus,
  useTelemetryHealth
} from '../hooks/useStatuses';
import { useCurrentFollowerProfile } from '../hooks/useFollowerSchema';
import useBoundingBoxHandlers from '../hooks/useBoundingBoxHandlers';
import { useConfigSection } from '../hooks/useConfig';
import { useAuthSession } from '../context/AuthSessionContext';

const resolveContinuousTargetSelection = (rawValue) => (
  String(rawValue ?? 'true').trim().toLowerCase() !== 'false'
);

const DashboardPage = () => {
  const continuousTargetSelection = resolveContinuousTargetSelection(
    process.env.REACT_APP_CONTINUOUS_TARGET_SELECTION
  );
  const classicSelectionPreferenceRef = useRef(continuousTargetSelection);
  const [selectionArmed, setSelectionArmed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [streamingProtocol, setStreamingProtocol] = useState('auto');
  const [operatorOverlaysVisible, setOperatorOverlaysVisible] = useState(true);
  const [snackbarOpen, setSnackbarOpen] = useState(false);
  const [snackbarMessage, setSnackbarMessage] = useState('');
  const [snackbarSeverity, setSnackbarSeverity] = useState('info');
  const [configDrawerOpen, setConfigDrawerOpen] = useState(false);
  const [smartModelSetupRequested, setSmartModelSetupRequested] = useState(false);
  const smartModelRetryRef = useRef(false);
  const { delegated, hasScope } = useAuthSession();
  const canExecuteActions = hasScope('actions:execute');
  const canRecord = hasScope('recordings:write');
  const canConfigure = hasScope('config:read');
  const canControl = hasScope('control:write');
  const gimbalControl = useGimbalControl(canExecuteActions);
  const cameraTracking = gimbalControl.enabled && gimbalControl.status?.target_engine !== 'local';

  const setClassicSelectionArmed = useCallback((nextValue) => {
    setSelectionArmed((currentValue) => {
      const resolvedValue = typeof nextValue === 'function'
        ? Boolean(nextValue(currentValue))
        : Boolean(nextValue);
      classicSelectionPreferenceRef.current = resolvedValue;
      return resolvedValue;
    });
  }, []);

  const checkInterval = 2000;

  const isFollowing = useFollowerStatus(checkInterval);
  const trackerStatus = useTrackerStatus(checkInterval);
  const { active: circuitBreakerActive } = useCircuitBreakerStatus(checkInterval);
  const {
    smartModeActive,
    activeModelName,
    smartTrackerRuntime,
    segmentationActive,
    segmentationCapability,
    refresh: refreshSmartModeStatus,
    loading: smartModeStatusLoading,
  } = useSmartModeStatus(checkInterval);
  const { telemetryStatus } = useTelemetryHealth(checkInterval);
  const { followingTelemetry: followerData } = useFollowingTelemetry(checkInterval);
  const { currentProfile } = useCurrentFollowerProfile();
  const {
    config: operatorUiConfig,
    loading: operatorUiLoading,
    error: operatorUiError,
  } = useConfigSection(canConfigure ? 'OperatorUI' : null);
  const requireFollowStartConfirmation = (
    operatorUiLoading
    || Boolean(operatorUiError)
    || typeof operatorUiConfig.REQUIRE_FOLLOW_START_CONFIRMATION !== 'boolean'
  )
    ? true
    : operatorUiConfig.REQUIRE_FOLLOW_START_CONFIRMATION;
  const executionMode = String(
    followerData?.execution_mode
      || followerData?.command_publication?.execution_mode
      || 'PX4'
  ).toUpperCase();
  const commandPreview = (
    followerData?.command_preview
    && typeof followerData.command_preview === 'object'
  ) ? followerData.command_preview : {};
  const smartModeKnown = typeof smartModeActive === 'boolean';
  const trackerModeControlsBlocked = cameraTracking || smartModeStatusLoading || !smartModeKnown;

  const {
    imageRef,
    startPos,
    currentPos,
    boundingBox,
    handlePointerDown,
    handlePointerMove,
    handlePointerUp,
    actionError: targetSelectionError,
    clearActionError: clearTargetSelectionError,
  } = useBoundingBoxHandlers(
    selectionArmed,
    setClassicSelectionArmed,
    smartModeActive === true,
    continuousTargetSelection,
  );

  const handleSelectionToggle = () => {
    if (trackerModeControlsBlocked || smartModeActive || !canExecuteActions) return;
    setClassicSelectionArmed((armed) => !armed);
  };

  useEffect(() => {
    if (!targetSelectionError) return;
    setSnackbarMessage(targetSelectionError);
    setSnackbarSeverity('error');
    setSnackbarOpen(true);
    clearTargetSelectionError();
  }, [clearTargetSelectionError, targetSelectionError]);

  useEffect(() => {
    if (trackerModeControlsBlocked || smartModeActive || !canExecuteActions) {
      setSelectionArmed(false);
      return;
    }
    setSelectionArmed(classicSelectionPreferenceRef.current);
  }, [canExecuteActions, smartModeActive, trackerModeControlsBlocked]);

  const handleButtonClick = async (endpoint, updateTrackingState = false, requestBody = null) => {
    try {
      const requestOptions = {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' }
      };
      if (requestBody) {
        requestOptions.body = JSON.stringify(requestBody);
      }

      const response = await apiFetch(endpoint, requestOptions);
      const data = await response.json();
      const legacyDetails = data.details || data.result?.legacy_result?.details || {};
      const isStartEndpoint = (
        endpoint === endpoints.offboardStartAction
      );
      const isStopEndpoint = (
        endpoint === endpoints.offboardStopAction
      );
      const isAbortEndpoint = (
        endpoint === endpoints.operatorAbortAction
      );
      const isRedetectEndpoint = (
        endpoint === endpoints.trackingRedetectAction
      );
      const isSegmentationEndpoint = (
        endpoint === endpoints.segmentationToggleAction
      );

      if (isStartEndpoint && legacyDetails.auto_stopped) {
        setSnackbarMessage('Follower was active - automatically restarted');
        setSnackbarSeverity('info');
        setSnackbarOpen(true);
      }

      if (isStartEndpoint && data.status === 'success') {
        if (!legacyDetails.auto_stopped) {
          setSnackbarMessage('Follower started successfully');
          setSnackbarSeverity('success');
          setSnackbarOpen(true);
        }
      } else if (isStopEndpoint && data.status === 'success') {
        setSnackbarMessage('Follower stopped successfully');
        setSnackbarSeverity('success');
        setSnackbarOpen(true);
      } else if (isAbortEndpoint && data.status === 'success') {
        setSnackbarMessage('Tracking activities cancelled');
        setSnackbarSeverity('success');
        setSnackbarOpen(true);
      } else if (isRedetectEndpoint && data.status === 'success') {
        setSnackbarMessage('Re-detect completed');
        setSnackbarSeverity('success');
        setSnackbarOpen(true);
      } else if (isSegmentationEndpoint && data.status === 'success') {
        const enabled = data.result?.legacy_result?.segmentation_active;
        setSnackbarMessage(`Selection assist ${enabled ? 'enabled' : 'disabled'}`);
        setSnackbarSeverity('info');
        setSnackbarOpen(true);
        await refreshSmartModeStatus({ suppressErrors: true });
      }

      if (!response.ok || data.status === 'failure') {
        console.error(`Action failed from ${endpoint}:`, data);
        setSnackbarMessage(isStartEndpoint ? followingStartFailureMessage(data)
          : `Operation failed: ${data.error || data.detail?.message || data.message || data.code || 'Unknown error'}`
        );
        setSnackbarSeverity('error');
        setSnackbarOpen(true);
      }

      if (updateTrackingState) {
        setSelectionArmed(false);
      }
    } catch (error) {
      console.error(`Error from ${endpoint}:`, error);
      setSnackbarMessage('Operation failed. Check console for details.');
      setSnackbarSeverity('error');
      setSnackbarOpen(true);
    }
  };

  const handleToggleSmartMode = async () => {
    if (trackerModeControlsBlocked || !canExecuteActions) {
      setSnackbarMessage('Tracker mode is unavailable or this session cannot change it.');
      setSnackbarSeverity('warning');
      setSnackbarOpen(true);
      return null;
    }
    try {
      const data = await apiFetchJson(endpoints.smartModeToggleAction, {
        method: 'POST',
        body: JSON.stringify(buildActionRequest(
          'toggle_smart_mode',
          { ui: 'dashboard_tracker_mode_control' }
        )),
      });
      if (data?.status === 'failure') {
        throw new Error(data.error || 'Smart mode toggle action failed');
      }

      const syncedMode = await refreshSmartModeStatus({ suppressErrors: true });
      const activeMode = typeof syncedMode === 'boolean' ? syncedMode : smartModeActive;

      setSmartModelSetupRequested(false);
      setSnackbarMessage(`Switched to ${activeMode ? 'Smart Tracker (AI)' : 'Classic Tracker'}`);
      setSnackbarSeverity('info');
      setSnackbarOpen(true);
      return activeMode;
    } catch (err) {
      console.error('Failed to toggle smart mode:', err);
      const modelSetupRequired = err?.data?.code === 'smart_model_unavailable';
      if (modelSetupRequired) {
        setSmartModelSetupRequested(true);
      }
      setSnackbarMessage(
        modelSetupRequired
          ? `${err.message} Classic remains active; select a model below to continue.`
          : err?.message || 'Failed to toggle smart mode'
      );
      setSnackbarSeverity(modelSetupRequired ? 'warning' : 'error');
      setSnackbarOpen(true);
      return null;
    }
  };

  const handleSmartModelSelected = async () => {
    if (smartModelRetryRef.current) return;
    smartModelRetryRef.current = true;
    try {
      const currentMode = await refreshSmartModeStatus({ suppressErrors: true });
      if (currentMode === true) {
        setSmartModelSetupRequested(false);
        setSnackbarMessage('Smart Tracker (AI) is active');
        setSnackbarSeverity('success');
        setSnackbarOpen(true);
        return;
      }
      if (currentMode !== false) {
        setSnackbarMessage('Model selected, but tracker mode status is unavailable. Smart mode was not changed.');
        setSnackbarSeverity('warning');
        setSnackbarOpen(true);
        return;
      }
      await handleToggleSmartMode();
    } finally {
      smartModelRetryRef.current = false;
    }
  };

  const handleSnackbarClose = () => setSnackbarOpen(false);

  // Keyboard shortcuts: M = toggle smart mode, R = toggle recording
  const handleKeyboardShortcut = useCallback((e) => {
    const tag = e.target.tagName;
    if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || e.target.isContentEditable) return;

    const key = e.key.toLowerCase();
    if (key === 'm' && !trackerModeControlsBlocked && canExecuteActions) {
      handleToggleSmartMode();
    } else if (key === 'r' && canRecord) {
      apiFetch(endpoints.recordingToggle, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
      }).catch((err) => console.error('Recording toggle failed:', err));
    }
  }, [canExecuteActions, canRecord, trackerModeControlsBlocked]);  // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    window.addEventListener('keydown', handleKeyboardShortcut);
    return () => window.removeEventListener('keydown', handleKeyboardShortcut);
  }, [handleKeyboardShortcut]);

  useEffect(() => {
    if (streamingProtocol === 'websocket' || streamingProtocol === 'webrtc' || streamingProtocol === 'auto') {
      setLoading(false);
      return;
    }

    const checkStream = setInterval(() => {
      const img = new Image();
      const crossOrigin = getMediaElementCrossOrigin();
      if (crossOrigin) {
        img.crossOrigin = crossOrigin;
      }
      img.src = videoFeed;
      img.onload = () => {
        setLoading(false);
        clearInterval(checkStream);
      };
      img.onerror = () => console.error('Error loading video feed');
    }, checkInterval);

    return () => clearInterval(checkStream);
  }, [streamingProtocol]);

  return (
    <Container
      maxWidth="xl"
      sx={{ py: { xs: 1, md: 2 }, px: { xs: 1, sm: 2, md: 3 }, mb: 2 }}
    >
      {loading ? (
        <Box display="flex" flexDirection="column" alignItems="center" justifyContent="center" minHeight="400px">
          <CircularProgress />
          <Typography variant="body1" align="center" sx={{ mt: 2 }}>
            Loading video feed, please wait...
          </Typography>
        </Box>
      ) : (
        <Stack spacing={1.5}>
          <OperationalStatusBar
            externalMode={cameraTracking}
            gimbalStatus={gimbalControl.status}
            trackerStatus={trackerStatus}
            smartModeActive={smartModeActive}
            activeModelName={activeModelName}
            smartTrackerRuntime={smartTrackerRuntime}
            isFollowing={isFollowing}
            circuitBreakerActive={circuitBreakerActive}
            telemetryStatus={telemetryStatus}
          />

          <Grid container spacing={1.5} alignItems="flex-start" sx={{ width: '100%', m: 0 }}>
            <Grid item xs={12} lg={canExecuteActions ? 8 : 12} sx={{ order: { xs: 1, lg: 1 } }}>
              <Paper variant="outlined" sx={{ overflow: 'hidden', position: 'relative', borderRadius: 1 }}>
                <RecordingIndicator />
                <BoundingBoxDrawer
                  externalControl={cameraTracking ? gimbalControl : null}
                  isTracking={trackerStatus.activeTracking}
                  selectionArmed={selectionArmed}
                  imageRef={imageRef}
                  startPos={startPos}
                  currentPos={currentPos}
                  boundingBox={boundingBox}
                  handlePointerDown={handlePointerDown}
                  handlePointerMove={handlePointerMove}
                  handlePointerUp={handlePointerUp}
                  videoSrc={videoFeed}
                  protocol={streamingProtocol}
                  smartModeActive={smartModeActive}
                  showOperatorOverlays={operatorOverlaysVisible}
                />
                <Divider />
                <Box
                  sx={{
                    p: 1.25,
                    display: 'grid',
                    gridTemplateColumns: {
                      xs: 'minmax(0, 1fr)',
                      sm: [
                        'minmax(220px, 1fr)',
                        canControl && 'auto',
                        canRecord && 'minmax(150px, 0.7fr)',
                      ].filter(Boolean).join(' '),
                    },
                    gap: 1.25,
                    alignItems: 'center',
                  }}
                >
                  <Stack direction="row" spacing={1} alignItems="center" sx={{ minWidth: 0 }}>
                    <FormControl variant="outlined" size="small" sx={{ minWidth: 118 }}>
                      <InputLabel>Protocol</InputLabel>
                      <Select
                        value={streamingProtocol}
                        onChange={(e) => setStreamingProtocol(e.target.value)}
                        label="Protocol"
                      >
                        <MenuItem value="auto">Auto</MenuItem>
                        <MenuItem value="webrtc">WebRTC</MenuItem>
                        <MenuItem value="websocket">WebSocket</MenuItem>
                        <MenuItem value="http">HTTP</MenuItem>
                      </Select>
                    </FormControl>
                    <Box sx={{ minWidth: 0, flex: 1 }}>
                      <StreamingStatusIndicator />
                    </Box>
                  </Stack>
                  {canControl && <OSDToggle compact onEnabledChange={setOperatorOverlaysVisible} />}
                  {canRecord && <RecordingQuickControl />}
                </Box>
              </Paper>
            </Grid>

            {canExecuteActions && <Grid item xs={12} lg={4} sx={{ order: { xs: 2, lg: 2 } }}>
              <Stack spacing={1.5}>
                {gimbalControl.enabled && <Paper variant="outlined" sx={{ borderRadius: 1 }}>
                  <GimbalControlPanel control={gimbalControl} />
                </Paper>}
                <Paper variant="outlined" sx={{ p: 1.5, borderRadius: 1 }}>
                  <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1.25 }}>
                    <TrackChanges color="primary" fontSize="small" />
                    <Typography variant="subtitle2" sx={{ fontWeight: 700, flex: 1 }}>Command</Typography>
                    <Tooltip title="Quick settings">
                      <IconButton size="small" aria-label="Open quick settings" onClick={() => setConfigDrawerOpen(true)}>
                        <SettingsIcon fontSize="small" />
                      </IconButton>
                    </Tooltip>
                  </Box>
                  <ActionButtons
                    externalMode={cameraTracking}
                    selectionArmed={selectionArmed}
                    trackingActive={trackerStatus.activeTracking}
                    trackerStatus={trackerStatus}
                    circuitBreakerActive={circuitBreakerActive}
                    isFollowing={isFollowing}
                    executionMode={executionMode}
                    commandPreviewReady={commandPreview.ready === true}
                    commandPreviewReason={commandPreview.reason || null}
                    smartModeActive={smartModeActive}
                    smartModeStatusLoading={smartModeStatusLoading}
                    segmentationActive={segmentationActive}
                    segmentationCapability={segmentationCapability}
                    requireFollowStartConfirmation={requireFollowStartConfirmation}
                    handleSelectionToggle={handleSelectionToggle}
                    handleButtonClick={handleButtonClick}
                    handleToggleSmartMode={handleToggleSmartMode}
                  />
                  {!cameraTracking && <Divider sx={{ my: 1.5 }} />}
                  <FollowerSessionControls active />
                  {!cameraTracking && (smartModeActive === true || smartModelSetupRequested ? (
                    <ModelQuickControl
                      setupMode={smartModeActive !== true}
                      onCancelSetup={() => setSmartModelSetupRequested(false)}
                      onModelSelected={
                        smartModeActive === true ? null : handleSmartModelSelected
                      }
                    />
                  ) : (
                    <TrackerSelector executionMode={executionMode} />
                  ))}
                  <Divider sx={{ my: 1.5 }} />
                  <FollowerQuickControl />
                </Paper>
              </Stack>
            </Grid>}
          </Grid>

          <Grid container spacing={1.5} sx={{ width: '100%', m: 0 }}>
            <Grid item xs={12} md={delegated ? 6 : 4}>
              <TrackerStatusCard />
            </Grid>
            <Grid item xs={12} md={delegated ? 6 : 4}>
              <FollowerStatusCard followerData={followerData} />
            </Grid>
            {!delegated && <Grid item xs={12} md={4}>
              <CircuitBreakerStatusCard />
            </Grid>}
          </Grid>

          <Accordion
            elevation={0}
            disableGutters
            sx={{
              borderTop: 1,
              borderBottom: 1,
              borderColor: 'divider',
              borderRadius: 0,
              '&:before': { display: 'none' },
            }}
          >
            <AccordionSummary expandIcon={<ExpandMore />}>
              <Typography variant="subtitle2" sx={{ fontWeight: 700 }}>Diagnostics and configuration</Typography>
            </AccordionSummary>
            <AccordionDetails sx={{ px: 0, pt: 0 }}>
            <Grid container spacing={2}>
              {canConfigure && <Grid item xs={12} md={6}>
                <SafetyConfigCard followerName={currentProfile?.mode} />
              </Grid>}
              <Grid item xs={12} md={canConfigure ? 6 : 12}>
                <StreamingStats />
              </Grid>
            </Grid>
            </AccordionDetails>
          </Accordion>
        </Stack>
      )}

      {/* Quick Config Drawer */}
      {canConfigure && <QuickConfigDrawer open={configDrawerOpen} onClose={() => setConfigDrawerOpen(false)} />}

      {/* Snackbar */}
      <Snackbar
        open={snackbarOpen}
        autoHideDuration={3000}
        onClose={handleSnackbarClose}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'center' }}
      >
        <Alert onClose={handleSnackbarClose} severity={snackbarSeverity} sx={{ width: '100%' }}>
          <Typography variant="body2">{snackbarMessage}</Typography>
        </Alert>
      </Snackbar>
    </Container>
  );
};

export default DashboardPage;
