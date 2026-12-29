import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import ModelsPage from './ModelsPage';

const mockUploadModel = jest.fn();
const mockResetUpload = jest.fn();
const mockSwitchModel = jest.fn();
const mockRefetch = jest.fn();
let mockModelsState;
let mockScopes;

jest.mock('../context/AuthSessionContext', () => ({
  useAuthSession: () => ({ hasScope: (scope) => mockScopes.includes(scope) }),
}));

jest.mock('../hooks/useModels', () => ({
  useModels: () => mockModelsState,
  useSwitchModel: () => ({ switchModel: mockSwitchModel, switching: false }),
  useDeleteModel: () => ({ deleteModel: jest.fn(), deleting: false }),
  useUploadModel: () => ({
    uploadModel: mockUploadModel,
    uploading: false,
    uploadProgress: 0,
    resetUpload: mockResetUpload,
  }),
  useModelLabels: () => ({ fetchLabels: jest.fn() }),
}));

jest.mock('../services/apiClient', () => ({
  downloadApiBlob: jest.fn(),
}));

describe('ModelsPage local model registration', () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockScopes = ['models:read', 'models:select', 'models:manage'];
    mockUploadModel.mockResolvedValue({ success: true, filename: 'trusted.pt' });
    mockModelsState = {
      models: {},
      currentModel: null,
      configuredGpuModel: null,
      configuredCpuModel: null,
      runtime: null,
      activeModelId: null,
      activeModelSource: 'none',
      activeModelSummary: null,
      capability: { available: true, reason: null },
      loading: false,
      error: null,
      refetch: mockRefetch,
      rescan: jest.fn(),
    };
  });

  test('does not expose arbitrary server-side URL ingestion', () => {
    render(<ModelsPage />);

    expect(screen.getByText('No models found. Upload a model below.')).toBeInTheDocument();
    expect(screen.getByText('Choose Model File')).toBeInTheDocument();
    expect(screen.getByLabelText('Expected SHA-256 (recommended)')).toBeInTheDocument();
    expect(screen.queryByLabelText('HTTPS URL')).not.toBeInTheDocument();
    expect(screen.queryByText('Download HTTPS')).not.toBeInTheDocument();
  });

  test('replaces model actions with the host capability boundary', () => {
    mockModelsState = {
      ...mockModelsState,
      capability: {
        available: false,
        reason: 'Secure model storage requires POSIX filesystem controls.',
      },
    };

    render(<ModelsPage />);

    expect(screen.getByText(/Model management is unavailable on this host/)).toHaveTextContent(
      'Secure model storage requires POSIX filesystem controls.'
    );
    expect(screen.queryByText('Choose Model File')).not.toBeInTheDocument();
    expect(screen.queryByText('No models found. Upload a model below.')).not.toBeInTheDocument();
  });

  test('retains trust-aware authenticated file upload options', async () => {
    render(<ModelsPage />);
    const file = new File(['checkpoint'], 'trusted.pt', { type: 'application/octet-stream' });

    fireEvent.change(screen.getByLabelText('Choose Model File'), {
      target: { files: [file] },
    });
    fireEvent.change(screen.getByLabelText('Expected SHA-256 (recommended)'), {
      target: { value: 'a'.repeat(64) },
    });
    fireEvent.change(screen.getByLabelText('Display name (optional)'), {
      target: { value: 'Aerial Vehicle Nano' },
    });
    fireEvent.click(screen.getByLabelText('I trust this checkpoint source and approve model loading'));
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }));

    await waitFor(() => {
      expect(mockUploadModel).toHaveBeenCalledWith(file, {
        autoExportNcnn: false,
        expectedSha256: 'a'.repeat(64),
        trustModel: true,
        displayName: 'Aerial Vehicle Nano',
        artifactFilename: 'trusted.pt',
      });
    });
  });

  test('applies the server suggestion after a storage-name collision', async () => {
    mockUploadModel.mockResolvedValue({
      success: false,
      error: "Model file 'trusted.pt' already exists",
      errorCode: 'MODEL_NAME_CONFLICT',
      suggestedFilename: 'trusted-2.pt',
    });
    render(<ModelsPage />);
    const file = new File(['checkpoint'], 'trusted.pt', { type: 'application/octet-stream' });

    fireEvent.change(screen.getByLabelText('Choose Model File'), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByLabelText('I trust this checkpoint source and approve model loading'));
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }));

    expect(await screen.findByDisplayValue('trusted-2.pt')).toBeInTheDocument();
    expect(screen.getByText(
      'That storage name already exists. Suggested: trusted-2.pt'
    )).toBeInTheDocument();
    expect(mockRefetch).not.toHaveBeenCalled();
  });

  test('reports a requested NCNN export failure without hiding model registration', async () => {
    mockUploadModel.mockResolvedValue({
      success: true,
      filename: 'trusted.pt',
      ncnnExported: false,
      ncnnExport: {
        success: false,
        error: 'pnnx is not installed',
      },
    });
    render(<ModelsPage />);
    const file = new File(['checkpoint'], 'trusted.pt', { type: 'application/octet-stream' });

    fireEvent.change(screen.getByLabelText('Choose Model File'), {
      target: { files: [file] },
    });
    fireEvent.click(screen.getByLabelText('I trust this checkpoint source and approve model loading'));
    fireEvent.click(screen.getByLabelText('Also export NCNN (CPU/edge)'));
    fireEvent.click(screen.getByRole('button', { name: 'Upload' }));

    expect(await screen.findByText(
      'Registered trusted.pt; NCNN export failed: pnnx is not installed'
    )).toBeInTheDocument();
    expect(mockRefetch).toHaveBeenCalledTimes(1);
  });

  test('distinguishes selected standby model and applies a new selection', async () => {
    mockModelsState = {
      ...mockModelsState,
      models: {
        selected: { name: 'selected.pt', path: 'models/selected.pt', task: 'detect' },
        alternate: { name: 'alternate.pt', path: 'models/alternate.pt', task: 'obb' },
      },
      currentModel: 'selected.pt',
      activeModelId: 'selected',
      activeModelSource: 'configured',
      activeModelSummary: {
        model_name: 'selected.pt',
        task: 'detect',
        num_labels: 3,
      },
    };
    mockSwitchModel.mockResolvedValue({
      success: true,
      action: 'model_configured',
    });

    render(<ModelsPage />);

    expect(screen.getByText('Selected Model')).toBeInTheDocument();
    expect(screen.getByText('selected')).toBeInTheDocument();
    expect(screen.getByRole('button', {
      name: 'selected.pt is selected for Smart Mode',
    })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByRole('button', {
      name: 'Select alternate.pt for Smart Mode',
    }));

    await waitFor(() => {
      expect(mockSwitchModel).toHaveBeenCalledWith('models/alternate.pt');
    });
    expect(await screen.findByText('Selected for Smart Mode: alternate.pt')).toBeInTheDocument();
    expect(mockRefetch).toHaveBeenCalledTimes(1);
  });

  function renderInventory(scopes) {
    mockScopes = scopes;
    mockModelsState.models = {
      alternate: { name: 'alternate.pt', path: 'models/alternate.pt', task: 'obb' },
    };

    render(<ModelsPage />);

    expect(screen.getByText('alternate.pt')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Download .pt file' })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Delete' })).not.toBeInTheDocument();
    expect(screen.queryByText('Add Model')).not.toBeInTheDocument();
  }

  test('a viewer can download models without choosing one for Smart Mode', () => {
    renderInventory(['models:read']);
    expect(screen.queryByRole('button', { name: 'Select alternate.pt for Smart Mode' })).not.toBeInTheDocument();
  });

  test('an operator can choose a model for Smart Mode', () => {
    renderInventory(['models:read', 'models:select']);
    expect(screen.getByRole('button', { name: 'Select alternate.pt for Smart Mode' })).toBeVisible();
  });

  test('uses immutable ids when two models share a display name', () => {
    mockModelsState = {
      ...mockModelsState,
      models: {
        selected: { name: 'Shared label', path: 'models/selected.pt', task: 'detect' },
        alternate: { name: 'Shared label', path: 'models/alternate.pt', task: 'detect' },
      },
      currentModel: 'selected.pt',
      activeModelId: 'selected',
      activeModelSource: 'configured',
      activeModelSummary: {
        model_name: 'Shared label',
        task: 'detect',
        num_labels: 3,
      },
    };

    render(<ModelsPage />);

    expect(screen.getByRole('button', {
      name: 'Shared label is selected for Smart Mode',
    })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', {
      name: 'Select Shared label for Smart Mode',
    })).toHaveAttribute('aria-pressed', 'false');
  });

  test('shows structured model selection errors to the operator', async () => {
    mockModelsState = {
      ...mockModelsState,
      models: {
        alternate: { name: 'alternate.pt', path: 'models/alternate.pt', task: 'obb' },
      },
    };
    mockSwitchModel.mockResolvedValue({
      success: false,
      error: 'Model trust evidence is missing',
    });

    render(<ModelsPage />);
    fireEvent.click(screen.getByRole('button', {
      name: 'Select alternate.pt for Smart Mode',
    }));

    expect(await screen.findByText('Model trust evidence is missing')).toBeInTheDocument();
  });

  test('shows the runtime fallback policy from the canonical backend field', () => {
    mockModelsState = {
      ...mockModelsState,
      currentModel: 'aerial.pt',
      runtime: {
        model_name: 'aerial.pt',
        effective_device: 'cuda',
        backend: 'cuda',
        fallback_enabled: true,
      },
      activeModelSource: 'runtime',
      activeModelSummary: {
        model_name: 'aerial.pt',
        task: 'detect',
        num_labels: 3,
      },
    };

    render(<ModelsPage />);

    expect(screen.getByText('GPU-to-CPU Fallback')).toBeInTheDocument();
    expect(screen.getByText('Enabled')).toBeInTheDocument();
  });
});
