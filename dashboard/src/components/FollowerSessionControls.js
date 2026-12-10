import React, { useEffect, useRef, useState } from 'react';
import { Box, Button, Collapse, Stack, TextField, Typography } from '@mui/material';
import RestoreIcon from '@mui/icons-material/Restore';
import SpeedIcon from '@mui/icons-material/Speed';
import StopCircleIcon from '@mui/icons-material/StopCircle';
import axios from '../services/apiClient';
import { endpoints } from '../services/apiEndpoints';
import { buildActionRequest } from '../services/actionRequests';
import { useAuthSession } from '../context/AuthSessionContext';

export const validSessionControls = (controls) => Array.isArray(controls) && controls.length <= 8
  && new Set(controls.map((control) => control.control_id)).size === controls.length
  && controls.every((control) => control.control_id && control.label && control.unit
    && ['minimum', 'step', 'value', 'revision'].every((field) => Number.isFinite(control[field]))
    && (control.maximum === null || Number.isFinite(control.maximum))
    && [undefined, 'translation_3d', 'equivalent_airspeed'].includes(control.speed_basis)
    && (control.description === undefined || control.description === null || typeof control.description === 'string')
    && (control.speed_basis !== 'equivalent_airspeed' || (control.aircraft_phase === 'fixed_wing'
      && Number.isInteger(control.guidance_generation) && control.guidance_generation >= 0 && control.minimum > 0 && control.value > 0))
    && control.minimum >= 0 && control.step > 0 && control.value >= 0
    && (control.speed_basis === 'equivalent_airspeed' || (control.value >= control.minimum
      && (control.maximum === null || control.value <= control.maximum))) && Number.isInteger(control.revision) && control.revision >= 0
    && typeof control.available === 'boolean' && typeof control.increase_allowed === 'boolean');

const limitText = (reason) => ({
  descent_limited: 'Minimum altitude: descent limited',
  climb_limited: 'Maximum altitude: climb limited',
  target_recovery: 'Reacquiring: speed increases paused',
  slowing_down: 'Slowing toward the requested speed',
  guidance_limited: 'Guidance, ramp or limits reduce the command',
  native_minimum_speed: 'Native minimum airspeed limits the command',
  native_maximum_speed: 'Native maximum airspeed limits the command',
}[reason] || (reason ? 'Speed adjustment unavailable' : ''));

const controlContext = (snapshot, id) => {
  const control = snapshot?.session_controls?.find((item) => item.control_id === id);
  if (!control?.available || !snapshot.following_active) return null;
  return JSON.stringify([snapshot.instance_id, snapshot.runtime_id, snapshot.follow_session_id,
    snapshot.follow_aircraft_uid, snapshot.follow_connection_generation, id, control.revision,
    control.guidance_generation ?? null, control.speed_basis ?? 'translation_3d']);
};

const speedBasisText = (control) => control.speed_basis === 'equivalent_airspeed' ? 'Requested airspeed' : 'Requested 3D speed';

export const speedText = (value, step) => {
  if (!Number.isFinite(value)) return 'Unavailable';
  const [coefficient, exponent = '0'] = String(step).toLowerCase().split('e');
  const decimalPlaces = (coefficient.split('.')[1]?.length || 0) - Number(exponent);
  const precision = Math.min(6, Math.max(0, decimalPlaces));
  return value.toLocaleString('en', {
    useGrouping: false,
    minimumFractionDigits: Math.min(1, precision), maximumFractionDigits: precision,
  });
};

export default function FollowerSessionControls({ active, showStop = false }) {
  const { hasScope } = useAuthSession();
  const [status, setStatus] = useState(null);
  const [fresh, setFresh] = useState(false);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState('');
  const [expanded, setExpanded] = useState('');
  const [detailsExpanded, setDetailsExpanded] = useState(false);
  const [editValue, setEditValue] = useState('');
  const editContext = useRef(null);
  const operation = useRef(null);
  const currentStatus = useRef(null);
  const mutationPending = useRef(false);
  const pressed = useRef(null);
  const stopRequest = useRef(null);
  const [stopPending, setStopPending] = useState(false);
  const [stopNotice, setStopNotice] = useState('');

  useEffect(() => {
    setExpanded('');
    setEditValue('');
    editContext.current = null;
    pressed.current = null;
  }, [status?.following_active, status?.instance_id, status?.runtime_id, status?.follow_session_id,
    status?.follow_aircraft_uid, status?.follow_connection_generation]);

  useEffect(() => {
    if (!active) {
      setStatus(null);
      setFresh(false);
      setPending(false);
      setNotice('');
      setStopPending(false);
      setStopNotice('');
      setExpanded('');
      setEditValue('');
      editContext.current = null;
      return undefined;
    }
    let disposed = false;
    let timer;
    let reading = null;
    let mutation = null;
    let revision = 0;
    const read = async () => {
      if (disposed || reading || mutationPending.current || document.hidden) return;
      const controller = new AbortController();
      reading = controller;
      const capturedRevision = revision;
      try {
        const { data } = await axios.get(endpoints.nativeFollowing, {
          signal: controller.signal, timeout: 3000, params: { control_contract_version: 2 },
        });
        if (!disposed && capturedRevision === revision) {
          if (data?.source !== 'native_following_status' || !validSessionControls(data.session_controls ?? [])) {
            throw new Error('Invalid following controls');
          }
          currentStatus.current = data;
          setStatus(data);
          setFresh(true);
        }
      } catch (error) {
        if (!disposed && capturedRevision === revision) {
          currentStatus.current = null;
          setFresh(false);
        }
      } finally {
        reading = null;
      }
    };
    operation.current = async (controlId, direction, context, absoluteValue) => {
      if (disposed || mutationPending.current || document.hidden) return;
      const snapshot = currentStatus.current;
      if (!context || context !== controlContext(snapshot, controlId)) return;
      const control = snapshot?.session_controls?.find((item) => item.control_id === controlId);
      if (!control?.available || !snapshot.following_active || (direction > 0 && !control.increase_allowed)) return;
      const reset = direction === 0;
      if (reset && (!control.reset_supported || !control.override_active)) return;
      const value = reset ? null : direction === null ? absoluteValue : Math.max(control.minimum,
        Math.min(control.maximum ?? Infinity, control.value + direction * control.step));
      if (!reset && (!Number.isFinite(value) || value === control.value || value < control.minimum
        || (control.maximum !== null && value > control.maximum)
        || (value > control.value && !control.increase_allowed))) return;
      mutationPending.current = true;
      revision += 1;
      reading?.abort();
      setPending(true);
      setNotice('');
      mutation = new AbortController();
      try {
        const { data } = await axios.post(endpoints.followingControlAction, {
          ...buildActionRequest('adjust_following_speed'),
          instance_id: snapshot.instance_id, runtime_id: snapshot.runtime_id,
          follow_session_id: snapshot.follow_session_id,
          aircraft_uid: snapshot.follow_aircraft_uid,
          connection_generation: snapshot.follow_connection_generation,
          control_id: controlId, value, expected_revision: control.revision,
          ...(Number.isInteger(control.guidance_generation) ? { guidance_generation: control.guidance_generation } : {}),
        }, { signal: mutation.signal, timeout: 5000 });
        if (data?.action_type !== 'following_control_set' || data.executed !== true || data.status !== 'success') {
          throw new Error('Adjustment was not acknowledged');
        }
      } catch (error) {
        if (!disposed) setNotice(error.response?.status === 409
          ? 'Speed or session changed. Review the current value and tap again.'
          : 'Adjustment was not confirmed. Refreshing status.');
      } finally {
        if (!disposed) {
          revision += 1;
          reading?.abort();
          mutationPending.current = false;
          currentStatus.current = null;
          setPending(false);
          setFresh(false);
          await read();
        }
      }
    };
    const visibility = () => {
      revision += 1;
      pressed.current = { cancelled: true };
      currentStatus.current = null;
      setFresh(false);
      reading?.abort();
      if (!document.hidden) read();
    };
    read();
    timer = setInterval(read, 1000);
    document.addEventListener('visibilitychange', visibility);
    return () => {
      disposed = true;
      revision += 1;
      clearInterval(timer);
      reading?.abort();
      mutation?.abort();
      stopRequest.current?.abort();
      stopRequest.current = null;
      operation.current = null;
      mutationPending.current = false;
      currentStatus.current = null;
      pressed.current = null;
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [active]);

  const stopFollowing = async () => {
    if (stopRequest.current || !hasScope('actions:execute')) return;
    const controller = new AbortController();
    stopRequest.current = controller;
    setStopPending(true);
    setStopNotice('');
    try {
      const { data } = await axios.post(endpoints.offboardStopAction,
        buildActionRequest('stop_following'), { signal: controller.signal, timeout: 5000 });
      if (data?.status !== 'success' || data.executed !== true) {
        throw new Error('Stop was not acknowledged');
      }
    } catch (error) {
      if (!controller.signal.aborted) setStopNotice('Stop was not confirmed. Check status and retry.');
    } finally {
      if (stopRequest.current === controller) {
        stopRequest.current = null;
        setStopPending(false);
      }
    }
  };

  const press = (id, direction) => {
    pressed.current = { id, direction, context: controlContext(currentStatus.current, id) };
  };
  const adjustmentHandlers = (id, direction) => ({
    onPointerDown: () => press(id, direction),
    onPointerCancel: () => { pressed.current = { cancelled: true }; },
    onBlur: () => {
      if (pressed.current?.id === id && pressed.current.direction === direction) pressed.current = { cancelled: true };
    },
    onKeyDown: (event) => {
      if (event.key === ' ' || event.key === 'Enter') {
        if (event.repeat) event.preventDefault();
        else press(id, direction);
      }
    },
    onClick: (event) => {
      const intent = pressed.current;
      pressed.current = null;
      // Assistive technology can activate a button without a preceding press.
      const context = intent?.id === id && intent.direction === direction ? intent.context
        : !intent && event.detail === 0 ? controlContext(currentStatus.current, id) : null;
      operation.current?.(id, direction, context);
    },
  });
  const following = status?.following_active === true;
  if (!active || (!following && (!showStop || fresh))) return null;
  return <Box>
    {showStop && <Button variant="contained" color="error" startIcon={<StopCircleIcon />}
      disabled={!hasScope('actions:execute') || stopPending} sx={{ minHeight: 44, mb: 1 }}
      onClick={stopFollowing}>
      {stopPending ? 'Stopping…' : status?.execution_mode === 'COMMAND_PREVIEW' ? 'Stop Test' : 'Stop Following'}
    </Button>}
    {(following ? status.session_controls || [] : []).map((control) => {
      const disabled = !fresh || pending || !control.available || !hasScope('actions:execute');
      const editorCurrent = fresh && editContext.current !== null
        && editContext.current === controlContext(status, control.control_id);
      const enteredValue = editValue.trim() ? Number(editValue) : NaN;
      const canApply = !disabled && editorCurrent && Number.isFinite(enteredValue)
        && enteredValue >= control.minimum && enteredValue !== control.value
        && (control.maximum === null || enteredValue <= control.maximum)
        && (enteredValue <= control.value || control.increase_allowed);
      return <Box key={control.control_id} sx={{ mt: 1 }}>
        <Typography variant="body2" sx={{ fontWeight: 600 }}>{control.label}</Typography>
        <Typography variant="caption" color="text.secondary">This session</Typography>
        <Stack direction="row" spacing={0.5} alignItems="center" useFlexGap flexWrap="wrap">
          <SpeedIcon sx={{ width: 20, height: 20, flexShrink: 0 }} titleAccess={control.label} />
          <Button variant="outlined" sx={{ minWidth: 44, width: 44, minHeight: 44, flexShrink: 0, p: 0, fontSize: '1.4rem' }} disabled={disabled || control.value <= control.minimum}
            aria-label={`Decrease requested speed by ${control.step} ${control.unit}`}
            {...adjustmentHandlers(control.control_id, -1)}>−</Button>
          <Button sx={{ minWidth: 80, minHeight: 44, flex: 1, px: 0.5, fontSize: '1rem', whiteSpace: 'nowrap', textTransform: 'none' }} aria-label={`${speedBasisText(control)} ${speedText(control.value, control.step)} ${control.unit}, this session. Show details`}
            title="Requested speed · tap to enter a value"
            aria-expanded={expanded === control.control_id}
            onClick={() => {
              setExpanded(expanded === control.control_id ? '' : control.control_id);
              setEditValue(speedText(control.value, control.step));
              setDetailsExpanded(false);
              editContext.current = controlContext(currentStatus.current, control.control_id);
            }}>
            {speedText(control.value, control.step)} {control.unit}
          </Button>
          <Button variant="outlined" sx={{ minWidth: 44, width: 44, minHeight: 44, flexShrink: 0, p: 0, fontSize: '1.4rem' }}
            disabled={disabled || !control.increase_allowed || (control.maximum !== null && control.value >= control.maximum)}
            aria-label={`Increase requested speed by ${control.step} ${control.unit}`}
            {...adjustmentHandlers(control.control_id, 1)}>+</Button>
          {control.reset_supported && <Button sx={{ minWidth: 44, width: 44, minHeight: 44, flexShrink: 0, p: 0 }}
            color={control.override_active ? 'warning' : 'inherit'}
            variant={control.override_active ? 'outlined' : 'text'}
            disabled={disabled || !control.override_active}
            aria-label="Restore saved speed limits"
            title="Restore saved speed limits; keep the current request or lower it to the saved limit"
            {...adjustmentHandlers(control.control_id, 0)}><RestoreIcon /></Button>}
        </Stack>
        <Collapse in={expanded === control.control_id}>
          <Stack direction="row" spacing={0.5} sx={{ my: 1 }}>
            <TextField size="small" label={`Requested speed (${control.unit})`} value={editValue}
              onChange={(event) => setEditValue(event.target.value)}
              inputProps={{ inputMode: 'decimal' }}
              sx={{ flex: 1, minWidth: 80, '& input': { minHeight: 27 } }} />
            <Button disabled={!canApply} sx={{ minWidth: 60, minHeight: 44 }} onClick={() => {
              operation.current?.(control.control_id, null, editContext.current, enteredValue);
              setExpanded('');
            }}>Apply</Button>
            <Button sx={{ minWidth: 60, minHeight: 44 }} onClick={() => setExpanded('')}>Cancel</Button>
          </Stack>
          {!editorCurrent && <Typography variant="caption" role="status">Speed or session changed. Close and reopen the editor.</Typography>}
          <Typography variant="caption" component="p">
            {control.maximum === null ? `From ${speedText(control.minimum, control.step)} ${control.unit}`
              : `${speedText(control.minimum, control.step)}–${speedText(control.maximum, control.step)} ${control.unit}`} · this session
          </Typography>
          <Button sx={{ minHeight: 44 }} aria-expanded={detailsExpanded}
            onClick={() => setDetailsExpanded(!detailsExpanded)}>{detailsExpanded ? 'Hide details' : 'Details'}</Button>
          <Collapse in={detailsExpanded}>
          <Typography variant="caption" component="p" sx={{ whiteSpace: 'pre-line' }}>{speedBasisText(control)} · this following session.
            {control.description ? `\n${control.description}` : ''}
            {control.reset_supported ? `\n${control.override_active ? 'Saved speed limits are overridden. Restore reapplies them and keeps or lowers this request.' : 'Saved speed limits apply.'}\nSaved ceiling: ${speedText(control.configured_maximum, control.step)} ${control.unit}.`
              : control.maximum === null ? ' No configured velocity ceiling.' : ` Maximum ${speedText(control.maximum, control.step)} ${control.unit}.`}
            {'\n'}{control.speed_basis === 'equivalent_airspeed'
              ? `Minimum ${speedText(control.minimum, control.step)} ${control.unit}. Requested airspeed reference; achieved speed depends on flight conditions. Stop ends following.`
              : 'Altitude and rate settings are unchanged. Zero stops translation; Stop ends following.'}
            {control.observed_speed_source === 'ground_speed_proxy'
              ? `\nGround-speed proxy: ${speedText(control.observed_speed_m_s, control.step)} ${control.unit}. Actual airspeed and stall margin are unavailable.`
              : control.observed_speed_source === 'native_airspeedless'
              ? '\nSensorless: actual airspeed and stall margin are unavailable.'
              : Number.isFinite(control.observed_speed_m_s)
                ? `\nObserved: ${speedText(control.observed_speed_m_s, control.step)} ${control.unit}${control.observed_speed_source === 'ground_minus_wind' ? ' · wind estimate' : ''}.` : ''}
            {Number.isFinite(control.effective_command_magnitude)
              ? `\nCommand: ${speedText(control.effective_command_magnitude, control.step)} ${control.unit}.` : ''}
          </Typography>
          </Collapse>
        </Collapse>
        <Typography variant="caption" role="status">{pending ? 'Updating…' : !fresh ? 'Refreshing…'
          : limitText(control.limiting_reason || control.reason_code)}</Typography>
      </Box>;
    })}
    {notice && <Typography variant="caption" role="status">{notice}</Typography>}
    {stopNotice && <Typography variant="caption" role="status">{stopNotice}</Typography>}
  </Box>;
}
