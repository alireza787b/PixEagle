import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { useAuthSession } from '../context/AuthSessionContext';
import { apiFetchJson } from '../services/apiClient';
import { endpoints } from '../services/apiEndpoints';
import CameraPairingPage from './CameraPairingPage';

jest.mock('../context/AuthSessionContext', () => ({ useAuthSession: jest.fn() }));
jest.mock('../services/apiClient', () => ({ apiFetchJson: jest.fn() }));

const origin = 'https://camera.example:8443';
const admin = { authenticated: true, usesBrowserSession: true, principal: { role: 'admin', subject: 'admin' } };
const pending = {
  operation_id: 'fc0428cb-332e-4884-8ad4-ff1683161f44',
  comparison: 'FC0428',
  binding: { station_origin: 'https://station.example', hw_id: 42, runtime_mode: 'sitl', camera_origin: origin },
  expires_at: Math.floor(Date.now() / 1000) + 120,
};

beforeEach(() => {
  jest.spyOn(window, 'location', 'get').mockReturnValue(new URL(origin + '/pixeagle/camera-pairing'));
  useAuthSession.mockReturnValue(admin);
  apiFetchJson.mockReset();
});

afterEach(() => {
  jest.restoreAllMocks();
  jest.useRealTimers();
});

test.each([
  ['Allow camera', true, 'approved'],
  ['Decline', false, 'declined'],
])('%s submits only the reviewed decision and clears it', async (action, accept, state) => {
  apiFetchJson.mockResolvedValueOnce({ pending }).mockResolvedValueOnce({
    state, operation_id: pending.operation_id, revision: 1,
  });
  render(<CameraPairingPage />);
  expect(await screen.findByText('FC0428')).toBeVisible();
  expect(screen.getByText('https://station.example')).toBeVisible();
  expect(screen.getByText(origin)).toBeVisible();
  expect(screen.getByText(/H42.*SITL/)).toBeVisible();
  expect(screen.getByText(/view only/i)).toBeVisible();
  expect(screen.queryByText(/open PixEagle as Viewers/i)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: action }));
  expect(await screen.findByText(new RegExp(state, 'i'))).toBeVisible();
  expect(screen.queryByText('FC0428')).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Allow camera' })).not.toBeInTheDocument();
  expect(apiFetchJson).toHaveBeenCalledTimes(2);
  expect(apiFetchJson).toHaveBeenLastCalledWith(endpoints.cameraPairing, expect.objectContaining({
    method: 'POST', body: JSON.stringify({ operation_id: pending.operation_id, accept }),
  }));
});

test('discloses station viewer sign-in before asking for approval', async () => {
  apiFetchJson.mockResolvedValueOnce({ pending: { ...pending, sign_in: true } }).mockResolvedValueOnce({
    state: 'approved', operation_id: pending.operation_id, revision: 1,
  });
  render(<CameraPairingPage />);
  expect(await screen.findByText(/signed-in MDS users can also open PixEagle as Viewers/i)).toHaveTextContent(
    'Viewer access includes downloading available recordings and model files.',
  );
  fireEvent.click(screen.getByRole('button', { name: 'Allow camera' }));
  expect(await screen.findByText(/approved/i)).toBeVisible();
  expect(apiFetchJson).toHaveBeenLastCalledWith(endpoints.cameraPairing, expect.objectContaining({
    method: 'POST', body: JSON.stringify({ operation_id: pending.operation_id, accept: true, sign_in: true }),
  }));
});

test.each([
  { ...admin, principal: { role: 'operator' } },
  { ...admin, usesBrowserSession: false },
  { ...admin, authenticated: false },
])('requires an authenticated browser administrator', (session) => {
  useAuthSession.mockReturnValue(session);
  render(<CameraPairingPage />);
  expect(screen.getByText(/administrator/i)).toBeVisible();
  expect(apiFetchJson).not.toHaveBeenCalled();
});

test.each([
  null,
  { ...pending, expires_at: 1 },
  { ...pending, binding: { ...pending.binding, camera_origin: 'https://other.example' } },
  { ...pending, binding: { ...pending.binding, station_origin: 'https://station.example/?private' } },
])('does not present a missing, expired or mismatched request', async (request) => {
  apiFetchJson.mockResolvedValueOnce({ pending: request });
  render(<CameraPairingPage />);
  await screen.findByRole('button', { name: 'Check again' });
  expect(screen.queryByText(/FC0428|private/)).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Allow camera' })).not.toBeInTheDocument();
});

test('an open request expires without polling or submitting', async () => {
  jest.useFakeTimers();
  apiFetchJson.mockResolvedValueOnce({ pending });
  render(<CameraPairingPage />);
  await screen.findByText('FC0428');
  act(() => jest.advanceTimersByTime(121000));
  expect(screen.getByText(/expired/i)).toBeVisible();
  expect(screen.queryByText('FC0428')).not.toBeInTheDocument();
  expect(apiFetchJson).toHaveBeenCalledTimes(1);
});

test('a lost reply requires a fresh read and never repeats approval', async () => {
  let rejectDecision;
  apiFetchJson.mockResolvedValueOnce({ pending })
    .mockImplementationOnce(() => new Promise((resolve, reject) => { rejectDecision = reject; }))
    .mockResolvedValueOnce({ pending: null });
  render(<CameraPairingPage />);
  fireEvent.click(await screen.findByRole('button', { name: 'Allow camera' }));
  expect(screen.getByRole('button', { name: 'Decline' })).toBeDisabled();
  await act(async () => rejectDecision(new Error('private')));
  expect(screen.queryByText(/FC0428|private/)).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Check again' }));
  await waitFor(() => expect(apiFetchJson).toHaveBeenCalledTimes(3));
  expect(apiFetchJson.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(1);
  expect(await screen.findByText(/no pending/i)).toBeVisible();
});

const approval = { operation_id: pending.operation_id, binding: pending.binding, revision: 3 };

test('only explicit confirmation removes the reviewed station', async () => {
  apiFetchJson.mockResolvedValueOnce({ pending: null, approved: approval })
    .mockResolvedValueOnce({ state: 'revoked', operation_id: approval.operation_id, revision: 4 });
  render(<CameraPairingPage />);
  expect(await screen.findByText(/H42.*SITL.*Approved station/)).toBeVisible();
  expect(screen.getByText('https://station.example')).toBeVisible();
  expect(screen.getByText(origin)).toBeVisible();
  expect(screen.queryByText('Allow camera')).not.toBeInTheDocument();
  fireEvent.click(screen.getByText('Remove station'));
  fireEvent.click(screen.getByText('Back'));
  expect(apiFetchJson).toHaveBeenCalledTimes(1);
  fireEvent.click(screen.getByText('Remove station'));
  fireEvent.click(screen.getByText('Remove access'));
  expect(await screen.findByText(/station access removed/i)).toBeVisible();
  expect(apiFetchJson).toHaveBeenLastCalledWith(endpoints.cameraPairing, {
    method: 'POST', body: JSON.stringify({ remove: approval }),
  });
});

test.each([
  () => Promise.reject({ response: { status: 409 } }),
  () => Promise.reject(new Error('lost response')),
  () => Promise.resolve({ state: 'revoked', operation_id: 'changed', revision: 4 }),
  () => Promise.resolve({ state: 'revoked', operation_id: approval.operation_id, revision: 7 }),
])('a stale or lost removal result offers a read only', async (reply) => {
  apiFetchJson.mockResolvedValueOnce({ pending: null, approved: approval })
    .mockImplementationOnce(reply).mockResolvedValueOnce({ pending: null });
  render(<CameraPairingPage />);
  fireEvent.click(await screen.findByText('Remove station'));
  fireEvent.click(screen.getByText('Remove access'));
  fireEvent.click(await screen.findByText('Check again'));
  expect(await screen.findByText(/no pending/i)).toBeVisible();
  expect(apiFetchJson.mock.calls.filter(([, options]) => options?.method === 'POST')).toHaveLength(1);
});
