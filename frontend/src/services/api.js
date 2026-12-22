const API_BASE = ''

function getToken() {
  return localStorage.getItem('token')
}

async function request(path, options = {}) {
  const headers = { ...options.headers }
  const token = getToken()
  if (token) headers['Authorization'] = `Bearer ${token}`
  const res = await fetch(`${API_BASE}${path}`, { ...options, headers })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = data.detail
    const message = typeof detail === 'string' ? detail : detail?.message || data.message || 'Request failed'
    throw new Error(message)
  }
  return data
}

async function downloadAuthenticatedFile(path, filename) {
  const token = getToken()
  const response = await fetch(`${API_BASE}${path}`, { headers: token ? { Authorization: `Bearer ${token}` } : {} })
  if (!response.ok) {
    const data = await response.json().catch(() => ({}))
    throw new Error(data.detail || 'Could not download the requested file.')
  }
  const url = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = url; link.download = filename; link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export const api = {
  register: (body) => request('/api/auth/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  login: (body) => request('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  getMe: () => request('/api/auth/me'),
  updateProfile: (body) => request('/api/auth/me', { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  updateProfilePicture: (file) => {
    const body = new FormData()
    body.append('file', file, file.name || 'profile-picture.jpg')
    return request('/api/auth/me/profile-picture', { method: 'POST', body })
  },
  createComplaint: (formData) => request('/api/complaints', { method: 'POST', body: formData }),
  getMyComplaints: () => request('/api/complaints/mine'),
  getCivicStats: () => request('/api/complaints/civic-stats'),
  getNearbyComplaints: ({ latitude, longitude, radius_km = 1 }) => request(`/api/complaints/nearby?${new URLSearchParams({ latitude, longitude, radius_km })}`),
  confirmExistingComplaint: (id) => request(`/api/complaints/${id}/confirm`, { method: 'POST' }),
  getMySmsNotifications: () => request('/api/notifications/sms'),
  getComplaint: (id) => request(`/api/complaints/${id}`),
  getAdminComplaints: (params = {}) => {
    const qs = new URLSearchParams(params).toString()
    return request(`/api/admin/complaints${qs ? `?${qs}` : ''}`)
  },
  getAdminComplaint: (id) => request(`/api/admin/complaints/${id}`),
  uploadAdminEvidence: (id, file, description = '') => {
    const body = new FormData()
    body.append('file', file, file.name)
    body.append('description', description)
    return request(`/api/admin/complaints/${id}/evidence`, { method: 'POST', body })
  },
  getAdminUsers: () => request('/api/admin/users'),
  getAiClassificationStatus: () => request('/api/admin/ai-classification/status'),
  trackAdminReportView: (id) => request(`/api/admin/complaints/${id}/view`, { method: 'POST' }),
  updateComplaint: (id, body) => request(`/api/admin/complaints/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  getAdminSmsNotifications: (id) => request(`/api/admin/complaints/${id}/sms-notifications`),
  previewAdminSms: (id, message) => request(`/api/admin/complaints/${id}/sms-preview`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message }) }),
  sendAdminProgressSms: (id, message) => request(`/api/admin/complaints/${id}/sms-notifications`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ message }) }),
  getSmsSetupStatus: () => request('/api/admin/sms-setup'),
  checkSmsSetup: () => request('/api/admin/sms-setup/check', { method: 'POST' }),
  saveSmsSetup: (body) => request('/api/admin/sms-setup/configure', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  previewSmsTest: (mobile_number) => request('/api/admin/sms-setup/test-preview', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ mobile_number }) }),
  sendSmsTest: (body) => request('/api/admin/sms-setup/test-send', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  activateLiveSms: () => request('/api/admin/sms-setup/activate-live', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ confirm_live: true }) }),
  retryAdminSms: (id) => request(`/api/admin/sms-notifications/${id}/retry`, { method: 'POST' }),
  reviewComplaintEvidence: (complaintId, evidenceId, review_note = '') => request(`/api/admin/complaints/${complaintId}/evidence/${evidenceId}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ review_note }) }),
  getPhotoVerification: (id) => request(`/api/admin/complaints/${id}/photo-verification`),
  getWaterLeakVerification: (id) => request(`/api/admin/complaints/${id}/water-verification`),
  getNearbyUtilityInfrastructure: (id, radius_m = 1000) => request(`/api/admin/complaints/${id}/nearby-utility-infrastructure?radius_m=${encodeURIComponent(radius_m)}`),
  getPotholeAssessments: (id) => request(`/api/admin/complaints/${id}/pothole-assessments`),
  addPotholeAssessment: (id, body) => request(`/api/admin/complaints/${id}/pothole-assessments`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  getUtilityInfrastructure: () => request('/api/admin/utility-infrastructure'),
  validateUtilityInfrastructure: (body) => request('/api/admin/utility-infrastructure/validate', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  importUtilityInfrastructure: (body) => request('/api/admin/utility-infrastructure', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  setUtilityInfrastructureActive: (id, active) => request(`/api/admin/utility-infrastructure/${id}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ active }) }),
  deleteUtilityInfrastructure: (id) => request(`/api/admin/utility-infrastructure/${id}`, { method: 'DELETE' }),
  addWaterLeakVerification: (id, body) => request(`/api/admin/complaints/${id}/water-verification`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  setWaterLeakPhotoLocation: (id, body) => request(`/api/admin/complaints/${id}/water-verification/photo-location`, { method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  downloadWaterPhotoMetadata: (id) => downloadAuthenticatedFile(`/api/admin/complaints/${id}/water-verification/photo-metadata.json`, `water-report-${id}-photo-metadata.json`),
  downloadWaterInspectionExport: (id, format) => downloadAuthenticatedFile(`/api/admin/complaints/${id}/water-verification/export.${format}`, `water-report-${id}-inspection.${format}`),
  addWasteVerification: (id, body) => request(`/api/admin/complaints/${id}/waste-verification`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  getWasteBoundaries: (id) => request(`/api/admin/complaints/${id}/waste-boundaries`),
  addWasteBoundary: (id, body) => request(`/api/admin/complaints/${id}/waste-boundaries`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  uploadWaterInspectionPhoto: (id, file, description = '') => {
    const body = new FormData()
    body.append('file', file, file.name)
    body.append('description', description)
    return request(`/api/admin/complaints/${id}/water-verification/evidence`, { method: 'POST', body })
  },
  getAnalytics: () => request('/api/admin/analytics'),
  getGeeOverlay: (lat, lon, radius_m = 25000) => request(`/api/admin/gee/overlay?${new URLSearchParams({ lat, lon, radius_m })}`),
  getGeeChangeDetection: (body) => request('/api/admin/gee/change-detection', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }),
  getGeeSentinel1: (params) => request(`/api/admin/gee/sentinel1?${new URLSearchParams(params)}`),
  analyzeWaterLeak: (body) => request('/api/admin/gee/leak-analysis', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  }),
  downloadAdminReport: async (id) => {
    const token = getToken()
    const response = await fetch(`${API_BASE}/api/admin/complaints/${id}/report.pdf`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
    if (!response.ok) {
      const data = await response.json().catch(() => ({}))
      throw new Error(data.detail || 'Could not generate the report PDF.')
    }
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement('a')
    link.href = url
    link.download = `report-${id}-review.pdf`
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  },
  analyzeProblemInput: (inputText) => request('/api/problem-analysis/analyze', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ input_text: inputText }),
  }),
  analyzePotholes: (formData) => request('/api/potholes/analyze', { method: 'POST', body: formData }),
  downloadPotholeReport: async (id) => {
    const headers = {}
    const token = getToken()
    if (token) headers.Authorization = `Bearer ${token}`
    const response = await fetch(`${API_BASE}/api/potholes/${id}/report.pdf`, { headers })
    if (!response.ok) {
      const data = await response.json().catch(() => ({}))
      throw new Error(typeof data.detail === 'string' ? data.detail : 'Could not download the pothole report.')
    }
    return response.blob()
  },
  sendChatbotMessage: (message, history = []) => request('/api/chatbot/message', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, history }),
  }),
}
