const API_BASE = '';

export async function uploadProject(file, onProgress) {
  const formData = new FormData();
  formData.append('file', file);

  const response = await fetch(`${API_BASE}/api/upload`, {
    method: 'POST',
    body: formData,
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Upload failed' }));
    throw new Error(err.detail || `HTTP ${response.status}`);
  }

  return response.json();
}

export async function auditCode(projectId, question, stream = false) {
  if (stream) {
    const response = await fetch(`${API_BASE}/api/audit`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project_id: projectId, question, stream: true }),
    });

    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }

    return response.body;
  }

  const response = await fetch(`${API_BASE}/api/audit`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, question, stream: false }),
  });

  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Audit failed' }));
    throw new Error(err.detail || `HTTP ${response.status}`);
  }

  return response.json();
}

export async function getProjectInfo(projectId) {
  const response = await fetch(`${API_BASE}/api/projects/${projectId}`);
  if (!response.ok) return null;
  return response.json();
}

export async function deleteProject(projectId) {
  const response = await fetch(`${API_BASE}/api/projects/${projectId}`, {
    method: 'DELETE',
  });
  if (!response.ok) throw new Error(`HTTP ${response.status}`);
  return response.json();
}

export function parseSSEStream(stream, onChunk, onSources, onDone) {
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  function processBuffer() {
    const lines = buffer.split('\n');
    buffer = lines.pop() || '';

    for (const line of lines) {
      if (!line.startsWith('data: ')) continue;
      const data = line.slice(6);

      if (data === '[DONE]') {
        onDone?.();
        return;
      }

      if (data.startsWith('__SOURCES__')) {
        const sourcesStr = data.slice(11);
        const sources = sourcesStr
          .split('\n')
          .filter(Boolean)
          .map(s => {
            const match = s.match(/\[(.+?)#L(\d+)-L(\d+)\]/);
            if (match) {
              return {
                file_path: match[1],
                start_line: parseInt(match[2]),
                end_line: parseInt(match[3]),
              };
            }
            return null;
          })
          .filter(Boolean);
        onSources?.(sources);
        continue;
      }

      onChunk?.(data);
    }
  }

  function read() {
    reader.read().then(({ done, value }) => {
      if (done) {
        processBuffer();
        onDone?.();
        return;
      }
      buffer += decoder.decode(value, { stream: true });
      processBuffer();
      read();
    }).catch(err => {
      console.error('SSE read error:', err);
      onDone?.();
    });
  }

  read();
}

export async function previewFix(request) {
  const response = await fetch(`${API_BASE}/api/fix/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Preview failed' }));
    throw new Error(err.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export async function applyFix(request) {
  const response = await fetch(`${API_BASE}/api/fix/apply`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Apply failed' }));
    throw new Error(err.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

export async function rollbackFix(request) {
  const response = await fetch(`${API_BASE}/api/fix/rollback`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(request),
  });
  if (!response.ok) {
    const err = await response.json().catch(() => ({ detail: 'Rollback failed' }));
    throw new Error(err.detail || `HTTP ${response.status}`);
  }
  return response.json();
}

const api = {
  uploadProject,
  auditCode,
  getProjectInfo,
  deleteProject,
  parseSSEStream,
  previewFix,
  applyFix,
  rollbackFix,
};

export default api;
