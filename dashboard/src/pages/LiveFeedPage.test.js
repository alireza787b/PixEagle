import { fireEvent, render, screen } from '@testing-library/react';
import LiveFeedPage from './LiveFeedPage';
import { apiFetch } from '../services/apiClient';
import { endpoints } from '../services/apiEndpoints';

let mockScopes;

jest.mock('../context/AuthSessionContext', () => ({
  useAuthSession: () => ({ hasScope: (scope) => mockScopes.includes(scope) }),
}));

jest.mock('../services/apiClient', () => ({
  apiFetch: jest.fn(),
}));

jest.mock('../components/VideoStream', () => () => <div>Video stream</div>);
jest.mock('../components/OSDToggle', () => () => <button>OSD toggle</button>);
jest.mock('../components/GStreamerQGCPanel', () => () => <button>QGC output</button>);
jest.mock('../components/StreamingStats', () => () => null);
jest.mock('../components/StreamingStatusIndicator', () => () => null);
jest.mock('../components/RecordingIndicator', () => () => null);
jest.mock('../components/RecordingQuickControl', () => () => <button>Record</button>);

beforeEach(() => {
  apiFetch.mockResolvedValue({ ok: true });
});

test('the delegated viewer can watch but cannot toggle recording with R', () => {
  mockScopes = ['media:read', 'control:read', 'recordings:read'];
  render(<LiveFeedPage />);

  expect(screen.getByText('Video stream')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Record' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'OSD toggle' })).not.toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'QGC output' })).not.toBeInTheDocument();
  fireEvent.keyDown(window, { key: 'r' });
  expect(apiFetch).not.toHaveBeenCalled();
});

test('the operator can toggle recording with R', () => {
  mockScopes = ['media:read', 'control:write', 'recordings:write'];
  render(<LiveFeedPage />);

  expect(screen.getByRole('button', { name: 'Record' })).toBeVisible();
  fireEvent.keyDown(window, { key: 'r' });
  expect(apiFetch).toHaveBeenCalledWith(
    endpoints.recordingToggle,
    expect.objectContaining({ method: 'POST' }),
  );
});
