// dashboard/src/services/apiEndpoints.js
// Dynamic host detection with reverse proxy support (e.g., ARK-OS at /pixeagle/)
import './apiClient';

/**
 * Get API configuration with smart defaults
 * - Auto-detects host from browser URL (works for localhost, LAN, remote)
 * - Supports explicit override via REACT_APP_API_HOST_OVERRIDE
 * - Detects reverse proxy mode when served behind /pixeagle/ subpath
 * - Detects protocol (http/https) from current page
 */
const getApiConfig = () => {
  // Check for explicit override (useful for reverse proxy, Docker, special deployments)
  const hostOverride = process.env.REACT_APP_API_HOST_OVERRIDE;

  // Auto-detect from browser URL (works for LAN, remote, localhost)
  const detectedHost = typeof window !== 'undefined'
    ? window.location.hostname
    : 'localhost';

  // Port configuration (can be overridden via env)
  const apiPort = process.env.REACT_APP_API_PORT || '5077';

  // Use override if set and non-empty, otherwise auto-detect
  const apiHost = (hostOverride && hostOverride.trim()) || detectedHost;

  // Protocol detection (match current page for CORS compatibility)
  const isHttps = typeof window !== 'undefined' && window.location.protocol === 'https:';
  const protocol = isHttps ? 'https' : 'http';
  const wsProtocol = isHttps ? 'wss' : 'ws';

  // Detect reverse proxy mode (e.g., ARK-OS serves dashboard at /pixeagle/)
  // When behind proxy, route API calls through /pixeagle-api/ instead of direct port
  const isBehindProxy = typeof window !== 'undefined'
    && window.location.pathname.startsWith('/pixeagle');

  let apiBaseUrl, wsBaseUrl;

  if (isBehindProxy) {
    // Behind reverse proxy: use nginx proxy path (no direct port access needed)
    const origin = typeof window !== 'undefined' ? window.location.origin : '';
    apiBaseUrl = `${origin}/pixeagle-api`;
    wsBaseUrl = `${wsProtocol}://${typeof window !== 'undefined' ? window.location.host : 'localhost'}/pixeagle-api`;
  } else {
    // Standalone mode: direct connection to API port
    apiBaseUrl = `${protocol}://${apiHost}:${apiPort}`;
    wsBaseUrl = `${wsProtocol}://${apiHost}:${apiPort}`;
  }

  return { apiBaseUrl, wsBaseUrl, apiHost, apiPort, protocol, wsProtocol, isBehindProxy };
};

const { apiBaseUrl, wsBaseUrl, apiHost, apiPort, protocol, wsProtocol, isBehindProxy } = getApiConfig();

// HTTP endpoints (using dynamic protocol for HTTPS support)
export const endpoints = {
  authSession: `${apiBaseUrl}/api/v1/auth/session`,
  authLogin: `${apiBaseUrl}/api/v1/auth/login`,
  authLogout: `${apiBaseUrl}/api/v1/auth/logout`,
  authUsers: `${apiBaseUrl}/api/v1/auth/users`,
  authUser: (username) => `${apiBaseUrl}/api/v1/auth/users/${encodeURIComponent(username)}`,
  authPassword: `${apiBaseUrl}/api/v1/auth/password`,
  cameraPairing: `${apiBaseUrl}/api/v1/camera-pairing`,
  offboardStartAction: `${apiBaseUrl}/api/v1/actions/offboard-start`,
  offboardStopAction: `${apiBaseUrl}/api/v1/actions/offboard-stop`,
  operatorAbortAction: `${apiBaseUrl}/api/v1/actions/operator-abort`,
  gimbalControl: `${apiBaseUrl}/api/v1/gimbal/control`,
  gimbalControlAction: `${apiBaseUrl}/api/v1/actions/gimbal-control`,
  trackingStartAction: `${apiBaseUrl}/api/v1/actions/tracking-start`,
  trackingStopAction: `${apiBaseUrl}/api/v1/actions/tracking-stop`,
  trackingRedetectAction: `${apiBaseUrl}/api/v1/actions/tracking-redetect`,
  segmentationToggleAction: `${apiBaseUrl}/api/v1/actions/segmentation-toggle`,
  smartModeToggleAction: `${apiBaseUrl}/api/v1/actions/smart-mode-toggle`,
  smartClickAction: `${apiBaseUrl}/api/v1/actions/smart-click`,
  managedSihStartAction: `${apiBaseUrl}/api/v1/actions/managed-sih-start`,
  managedSihStopAction: `${apiBaseUrl}/api/v1/actions/managed-sih-stop`,
  trackerRestartAction: `${apiBaseUrl}/api/v1/actions/tracker-restart`,
  trackerSwitchAction: `${apiBaseUrl}/api/v1/actions/tracker-switch`,
  nativeIntegrationContext: `${apiBaseUrl}/api/v1/integration/context`,
  nativeTargetState: `${apiBaseUrl}/api/v1/integration/target-state`,
  nativeFollowing: `${apiBaseUrl}/api/v1/integration/following`,
  followingControlAction: `${apiBaseUrl}/api/v1/actions/following-control`,
  status: `${apiBaseUrl}/status`,
  runtimeStatus: `${apiBaseUrl}/api/v1/runtime/status`,
  followingStatus: `${apiBaseUrl}/api/v1/following/status`,
  followingTelemetry: `${apiBaseUrl}/api/v1/following/telemetry`,
  telemetryHealth: `${apiBaseUrl}/api/v1/telemetry/health`,
  logsStatus: `${apiBaseUrl}/api/v1/logs/status`,
  logSessions: `${apiBaseUrl}/api/v1/logs/sessions`,
  logSessionEntries: (runId) => `${apiBaseUrl}/api/v1/logs/sessions/${encodeURIComponent(runId)}`,
  logSessionExport: (runId) => `${apiBaseUrl}/api/v1/logs/sessions/${encodeURIComponent(runId)}/export`,
  frontendErrorReport: `${apiBaseUrl}/api/v1/logs/frontend-errors`,
  streamingClientConfig: `${apiBaseUrl}/api/v1/streams/client-config`,
  streamingMediaHealth: `${apiBaseUrl}/api/v1/streams/media-health`,
  streamingStatus: `${apiBaseUrl}/api/streaming/status`,
  trackerCatalog: `${apiBaseUrl}/api/v1/tracking/catalog`,
  trackerRuntimeStatus: `${apiBaseUrl}/api/v1/tracking/runtime-status`,
  trackingTelemetry: `${apiBaseUrl}/api/v1/tracking/telemetry`,
  trackerData: `${apiBaseUrl}/telemetry/tracker_data`,
  followerData: `${apiBaseUrl}/telemetry/follower_data`,
  followerSchema: `${apiBaseUrl}/api/follower/schema`,
  followerProfiles: `${apiBaseUrl}/api/follower/profiles`,
  followerCurrentProfile: `${apiBaseUrl}/api/follower/current-profile`,
  followerSwitchProfile: `${apiBaseUrl}/api/follower/switch-profile`,
  // Circuit breaker endpoints
  circuitBreakerStatus: `${apiBaseUrl}/api/circuit-breaker/status`,
  circuitBreakerSetAction: `${apiBaseUrl}/api/v1/actions/circuit-breaker-set`,
  circuitBreakerStats: `${apiBaseUrl}/api/circuit-breaker/statistics`,

  // OSD endpoints
  osdStatus: `${apiBaseUrl}/api/osd/status`,
  toggleOsd: `${apiBaseUrl}/api/osd/toggle`,
  osdPresets: `${apiBaseUrl}/api/osd/presets`,
  loadOsdPreset: (presetName) => `${apiBaseUrl}/api/osd/preset/${presetName}`,
  osdColorModes: `${apiBaseUrl}/api/osd/color-modes`,
  setOsdColorMode: (mode) => `${apiBaseUrl}/api/osd/color-mode/${mode}`,
  osdModes: `${apiBaseUrl}/api/osd/modes`,

  // GStreamer QGC Output endpoints
  gstreamerStatus: `${apiBaseUrl}/api/gstreamer/status`,
  toggleGstreamer: `${apiBaseUrl}/api/gstreamer/toggle`,

  // Recording endpoints
  recordingStart: `${apiBaseUrl}/api/recording/start`,
  recordingPause: `${apiBaseUrl}/api/recording/pause`,
  recordingResume: `${apiBaseUrl}/api/recording/resume`,
  recordingStop: `${apiBaseUrl}/api/recording/stop`,
  recordingStatus: `${apiBaseUrl}/api/recording/status`,
  recordingToggle: `${apiBaseUrl}/api/recording/toggle`,
  recordingsList: `${apiBaseUrl}/api/recordings`,
  recordingDownload: (filename) => `${apiBaseUrl}/api/recordings/${encodeURIComponent(filename)}`,
  recordingDelete: (filename) => `${apiBaseUrl}/api/recordings/${encodeURIComponent(filename)}`,
  storageStatus: `${apiBaseUrl}/api/storage/status`,
  recordingIncludeOsd: (enabled) => `${apiBaseUrl}/api/recording/include-osd/${enabled}`,

  // Detection Model Management endpoints
  models: `${apiBaseUrl}/api/models`,
  activeModel: `${apiBaseUrl}/api/models/active`,
  modelLabels: (modelId) => `${apiBaseUrl}/api/models/${encodeURIComponent(modelId)}/labels`,
  switchModel: `${apiBaseUrl}/api/models/switch`,
  modelUpload: `${apiBaseUrl}/api/models/upload`,
  modelFile: (modelId) => `${apiBaseUrl}/api/models/${encodeURIComponent(modelId)}/file`,
  modelDelete: (modelId) => `${apiBaseUrl}/api/models/${modelId}`,

  // Safety configuration endpoints (v3.5.0+)
  safetyConfig: `${apiBaseUrl}/api/safety/config`,
  safetyLimits: (followerName) => `${apiBaseUrl}/api/safety/limits/${followerName}`,

  // Enhanced safety/config endpoints (v5.0.0+)
  effectiveLimits: (followerName) => `${apiBaseUrl}/api/config/effective-limits${followerName ? `?follower_name=${followerName}` : ''}`,
  relevantSections: (followerMode) => `${apiBaseUrl}/api/config/sections/relevant${followerMode ? `?follower_mode=${followerMode}` : ''}`,
  currentFollowerMode: `${apiBaseUrl}/api/follower/current-mode`,

  // Configuration management endpoints (v4.0.0+)
  configSchema: `${apiBaseUrl}/api/config/schema`,
  configSectionSchema: (section) => `${apiBaseUrl}/api/config/schema/${section}`,
  configSections: `${apiBaseUrl}/api/config/sections`,
  configCategories: `${apiBaseUrl}/api/config/categories`,
  configCurrent: `${apiBaseUrl}/api/config/current`,
  configCurrentSection: (section) => `${apiBaseUrl}/api/config/current/${section}`,
  configDefault: `${apiBaseUrl}/api/config/default`,
  configDefaultSection: (section) => `${apiBaseUrl}/api/config/default/${section}`,
  configUpdateParameter: (section, param) => `${apiBaseUrl}/api/config/${section}/${param}`,
  configUpdateSection: (section) => `${apiBaseUrl}/api/config/${section}`,
  configValidate: `${apiBaseUrl}/api/config/validate`,
  configDiff: `${apiBaseUrl}/api/config/diff`,
  configDefaultsSync: `${apiBaseUrl}/api/config/defaults-sync`,
  configDefaultsSyncPlan: `${apiBaseUrl}/api/config/defaults-sync/plan`,
  configDefaultsSyncApply: `${apiBaseUrl}/api/config/defaults-sync/apply`,
  configRevert: `${apiBaseUrl}/api/config/revert`,
  configRevertSection: (section) => `${apiBaseUrl}/api/config/revert/${section}`,
  configRevertParameter: (section, param) => `${apiBaseUrl}/api/config/revert/${section}/${param}`,
  configHistory: `${apiBaseUrl}/api/config/history`,
  configRestore: (backupId) => `${apiBaseUrl}/api/config/restore/${backupId}`,
  configExport: `${apiBaseUrl}/api/config/export`,
  configImport: `${apiBaseUrl}/api/config/import`,
  configSearch: `${apiBaseUrl}/api/config/search`,
  configAudit: `${apiBaseUrl}/api/config/audit`,
  configEditor: `${apiBaseUrl}/api/v1/config/editor`,
  configSaveAction: `${apiBaseUrl}/api/v1/actions/config-save`,
  nativeConfigStatus: `${apiBaseUrl}/api/v1/integration/config`,
  configApplyAction: `${apiBaseUrl}/api/v1/actions/config-apply`,
  configRuntimeStatus: `${apiBaseUrl}/api/v1/config/runtime-status`,

  // System management endpoints (v4.0.0+)
  softwareUpdate: `${apiBaseUrl}/api/v1/system/software-update`,
  installSoftwareUpdate: `${apiBaseUrl}/api/v1/actions/software-update`,
  systemAbout: `${apiBaseUrl}/api/v1/system/about`,
  sitlValidationStatus: `${apiBaseUrl}/api/v1/sitl/status`,
  systemStatus: `${apiBaseUrl}/api/system/status`,
  systemRestartAction: `${apiBaseUrl}/api/v1/actions/system-restart`,
  systemConfig: `${apiBaseUrl}/api/system/config`,
  videoHealth: `${apiBaseUrl}/api/video/health`,
  videoReconnect: `${apiBaseUrl}/api/video/reconnect`,
};

// Video feed endpoint
export const videoFeed = `${apiBaseUrl}/video_feed`;

// WebSocket endpoints (using dynamic wsProtocol for WSS support)
export const websocketVideoFeed = `${wsBaseUrl}/ws/video_feed`;

// WebRTC Signaling Endpoint
export const webrtcSignalingEndpoint = `${wsBaseUrl}/ws/webrtc_signaling`;

// Streaming status endpoint
export const streamingStatus = endpoints.streamingStatus;

// Export config for debugging/logging
export const apiConfig = { apiHost, apiPort, protocol, wsProtocol, isBehindProxy };
