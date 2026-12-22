import { useEffect, useState } from 'react'
import { api } from '../services/api'
import './ClassificationIntegration.css'

export default function ClassificationIntegration() {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let current = true
    api.getAiClassificationStatus().then((data) => { if (current) setStatus(data) }).catch((requestError) => { if (current) setError(requestError.message || 'Could not load classifier status.') })
    return () => { current = false }
  }, [])

  return <div className="apd-card apd-reports-card ai-integration-card">
    <div className="apd-card-heading"><div><span className="apd-eyebrow">MODEL READINESS</span><h2>AI-assisted classification</h2><p>Classification readiness from the protected backend configuration endpoint.</p></div><span className="ai-inactive-badge">AI inference inactive</span></div>
    {error ? <div className="apd-error" role="alert">{error}</div> : !status ? <div className="apd-loading" role="status">Checking classifier configuration…</div> : <>
      <div className="ai-readiness-grid"><div><small>Current report suggestions</small><b>Rule-based text and image heuristics</b><span>These are not a trained model or verified AI classifications.</span></div><div><small>AI classifier provider</small><b>Not connected</b><span>Automatic AI inference and correction history are not implemented yet.</span></div><div><small>OpenAI key</small><b>{status.openai_key_configured ? 'Configured for other optional features' : 'Not configured'}</b><span>{status.openai_key_configured ? 'This key does not activate report classification.' : 'The key is read by the backend only; it is never sent to the browser.'}</span></div><div><small>Configured model name</small><b>{status.configured_model || 'Not set'}</b><span>A model name alone does not indicate an active classifier.</span></div></div>
      <section className="ai-setup-note"><h3>Configuration and activation</h3><ol><li>Store any provider key in <code>backend/.env</code> as <code>OPENAI_API_KEY=…</code>; never put credentials in frontend files or commit them.</li><li>Restart the backend after changing environment settings.</li><li>A real classification provider, confidence handling, admin corrections, and persistent correction history still need to be implemented and validated before AI classification can be enabled.</li></ol><p>This screen reports current readiness only. It does not generate predictions or change report categories.</p></section>
    </>}
  </div>
}
