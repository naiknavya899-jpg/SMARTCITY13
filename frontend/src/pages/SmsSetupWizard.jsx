import { useEffect, useState } from 'react'
import { api } from '../services/api'
import './SmsSetupWizard.css'

const DLT_EXAMPLE = 'UrbanEye report {#var#}: {#var#}. View details in the UrbanEye dashboard.'
const FLOW_EXAMPLE = 'UrbanEye report ##VAR1##: ##VAR2##. View details in the UrbanEye dashboard.'

function Pill({ good, children }) { return <span className={`smsw-pill${good ? ' is-good' : ' is-pending'}`}><i/>{children}</span> }

export default function SmsSetupWizard() {
  const [status, setStatus] = useState(null)
  const [checking, setChecking] = useState(false)
  const [saving, setSaving] = useState(false)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [checkedAt, setCheckedAt] = useState('')
  const [form, setForm] = useState({ auth_key: '', flow_id: '', sender_id: '', dlt_template_id: '', dlt_content: DLT_EXAMPLE, flow_content: FLOW_EXAMPLE, dlt_approved: false, replace_existing: false })
  const [testMobile, setTestMobile] = useState('')
  const [preview, setPreview] = useState(null)
  const [consentConfirmed, setConsentConfirmed] = useState(false)
  const [sendConfirmed, setSendConfirmed] = useState(false)

  const refresh = async () => setStatus(await api.getSmsSetupStatus())
  useEffect(() => { refresh().catch((e) => setError(e.message || 'Could not load SMS setup status.')) }, [])
  const edit = (key, value) => { setForm((current) => ({ ...current, [key]: value })); setError(''); setNotice('') }

  const runCheck = async () => {
    setChecking(true); setError(''); setNotice('')
    try {
      const result = await api.checkSmsSetup()
      setStatus(result); setCheckedAt(result.checked_at)
      setNotice(result.provider_contacted ? 'Unexpected provider call status.' : 'Local checks complete. MSG91 was not contacted and no SMS was sent.')
    } catch (e) { setError(e.message || 'Configuration check failed.') }
    finally { setChecking(false) }
  }

  const save = async (event) => {
    event.preventDefault(); setSaving(true); setError(''); setNotice('')
    try {
      const result = await api.saveSmsSetup(form)
      setForm((current) => ({ ...current, auth_key: '', flow_id: '', sender_id: '', dlt_template_id: '', dlt_approved: false, replace_existing: false }))
      setNotice(`${result.message} The Auth Key was not returned to the browser.`)
    } catch (e) { setError(e.message || 'Could not save MSG91 settings.') }
    finally { setSaving(false) }
  }

  const previewTest = async () => {
    setError(''); setNotice(''); setPreview(null); setConsentConfirmed(false); setSendConfirmed(false)
    try { setPreview(await api.previewSmsTest(testMobile)) }
    catch (e) { setError(e.message || 'Could not preview this test SMS.') }
  }

  const sendTest = async () => {
    setSending(true); setError(''); setNotice('')
    try {
      const result = await api.sendSmsTest({ mobile_number: testMobile, confirm_send: sendConfirmed, confirm_consent: consentConfirmed })
      setNotice(`Test SMS status: ${result.status}. ${result.provider_response}`)
      setPreview(null); setConsentConfirmed(false); setSendConfirmed(false); await refresh()
    } catch (e) { setError(e.message || 'Test SMS request failed.') }
    finally { setSending(false) }
  }

  const activate = async () => {
    if (!window.confirm('Activate real MSG91 delivery? New eligible notifications may be sent to users who opted in.')) return
    setError(''); setNotice('')
    try { const result = await api.activateLiveSms(); setNotice(`${result.message} Simulation remains active until the backend restarts.`) }
    catch (e) { setError(e.message || 'Could not activate live SMS.') }
  }

  const checkLabels = {
    sms_mode_supported: 'SMS mode is supported', auth_key_present: 'MSG91 Auth Key is configured',
    flow_id_present: 'MSG91 Flow ID is configured', sender_id_present: 'Sender ID is recorded',
    dlt_template_id_present: 'DLT content-template ID is recorded', dlt_approval_recorded: 'DLT approval is recorded',
    template_mapping_valid: 'DLT and Flow text/variables match', consent_and_mobile_checks_enforced: 'Consent and mobile validation are enforced',
    env_git_ignored: 'Backend .env is ignored by Git',
  }

  return <div className="smsw-page">
    <div className="smsw-heading"><div><span>ADMIN SETTINGS</span><h2>SMS Configuration</h2><p>Configure MSG91 without exposing secrets, then validate locally before an explicitly confirmed test or live activation.</p></div><button onClick={runCheck} disabled={checking}>{checking ? 'Checking…' : 'Check Configuration'}</button></div>
    {error && <div className="smsw-alert is-error" role="alert">{error}</div>}{notice && <div className="smsw-alert" role="status">{notice}</div>}
    <section className="smsw-status-grid" aria-label="Current SMS configuration">
      <article><small>Current SMS mode</small><b>{status?.mode || 'Loading…'}</b><span>{status?.mode === 'msg91' ? 'Live provider mode' : 'No live SMS is being sent'}</span></article>
      <article><small>MSG91 configuration</small><b>{status?.ready_for_live ? 'Ready after test' : 'Incomplete'}</b><span>{status?.provider || 'MSG91 Flow'}</span></article>
      <article><small>Auth Key</small><Pill good={Boolean(status?.auth_key_configured)}>{status?.auth_key_configured ? 'Configured · value hidden' : 'Not configured'}</Pill><span>The key is never returned by the backend.</span></article>
      <article><small>Flow Template ID</small><Pill good={Boolean(status?.flow_id_configured)}>{status?.flow_id_configured ? 'Configured' : 'Not configured'}</Pill><span>MSG91 Flow selection</span></article>
      <article><small>Sender ID</small><Pill good={Boolean(status?.sender_id_configured)}>{status?.sender_id_configured ? 'Recorded' : 'Not recorded'}</Pill><span>Applied in the MSG91 Flow settings</span></article>
      <article><small>DLT registration</small><Pill good={Boolean(status?.dlt_approval_recorded_by_admin && status?.dlt_template_id_configured)}>{status?.dlt_approval_recorded_by_admin && status?.dlt_template_id_configured ? 'Admin marked approved' : 'Not confirmed'}</Pill><span>{status?.dlt_approval_note || 'Provider portal approval must be checked manually.'}</span></article>
      <article><small>SMS consent</small><b>{status?.consent?.opted_in_users ?? '—'} opted-in accounts</b><span>{status?.consent?.with_valid_mobile ?? '—'} have valid mobile numbers. Sending checks consent per recipient.</span></article>
      <article><small>Last test</small><b>{status?.latest_test?.status || 'Not tested'}</b><span>{status?.latest_test?.provider_response || 'No test SMS has been attempted.'}</span></article>
    </section>

    <section className="smsw-card smsw-steps"><div className="smsw-card-title"><div><span>GUIDED SETUP</span><h3>Configure MSG91 and Indian DLT</h3></div><Pill good={Boolean(status?.env_git_ignored)}>{status?.env_git_ignored ? '.env ignored by Git' : '.env ignore needs attention'}</Pill></div>
      <ol>
        <li><b>Create or access your MSG91 account</b><p>Use the account owned by your organization and keep access to its developer/API settings.</p><a href="https://msg91.com/" target="_blank" rel="noreferrer">MSG91 account ↗</a></li>
        <li><b>Register the sender and applicable DLT details</b><p>Complete Principal Entity, header/sender, telemarketer mapping and consent requirements as applicable. The wizard can record your approval, but cannot query the telecom portal to prove it.</p><a href="https://trai.gov.in/advice-to-senders" target="_blank" rel="noreferrer">TRAI advice to senders ↗</a></li>
        <li><b>Register a compliant content template, then map it to an MSG91 Flow</b><p>MSG91's current India guidance says 1–2 DLT variables; DLT uses <code>{'{#var#}'}</code> while Flow uses named fields such as <code>##VAR1##</code>. Do not assume the previous four-variable format is approved. If an approved template does not match, register a new template and obtain approval; do not edit the approved text in place.</p><a href="https://msg91.com/help/dlt-registration-in-india/dlt-content-template-faqs/" target="_blank" rel="noreferrer">MSG91 DLT content FAQ ↗</a> · <a href="https://msg91.com/help/dlt-registration-in-india/map-approved-dlt-template-id-with-respective-flow-id-on-msg91-panel" target="_blank" rel="noreferrer">Map DLT template to Flow ↗</a> · <a href="https://docs.msg91.com/sms/send-sms" target="_blank" rel="noreferrer">MSG91 Flow API ↗</a></li>
        <li><b>Enter settings through the secured backend form</b><p>The Auth Key is posted only to the admin backend and written to the ignored backend <code>.env</code>. It is not stored in browser storage or returned. Saving never changes SMS mode; restart the backend afterward.</p></li>
        <li><b>Run local validation</b><p>Checks configuration presence, template mapping, Git ignore, and that consent/mobile checks exist. This check does not contact MSG91.</p></li>
        <li><b>Preview and send one opted-in test</b><p>Enter a number that belongs to an account with SMS consent enabled. Confirm the exact message and both consent/send confirmations. A provider acceptance is not handset delivery.</p></li>
      </ol>
    </section>

    <section className="smsw-card smsw-template-guide"><span>RECOMMENDED TWO-VARIABLE DESIGN</span><h3>Keep the registered text predictable</h3><p><b>VAR1</b> is the numeric report reference. <b>VAR2</b> is a short alphanumeric category/status/progress summary capped at 40 characters. The backend strips punctuation and private contact details from that dynamic value. MSG91's carrier guidance can vary; confirm the allowed variable tags and exact registered text on your DLT provider's portal.</p><div><small>DLT text to register (example)</small><code>{DLT_EXAMPLE}</code><small>Matching MSG91 Flow text (example)</small><code>{FLOW_EXAMPLE}</code></div><p className="smsw-warning">Replace the sample brand with your registered brand and obtain approval for the exact content before saving. Changing an approved template may require new DLT approval.</p>
    </section>

    <section className="smsw-card"><div className="smsw-card-title"><div><span>STEP 4 · BACKEND ONLY</span><h3>Save MSG91 configuration</h3><p>Existing values are never replaced unless you explicitly confirm replacement.</p></div></div>
      <form className="smsw-config-form" onSubmit={save}>
        <label>MSG91 Auth Key<input type="password" autoComplete="new-password" value={form.auth_key} onChange={(e) => edit('auth_key', e.target.value)} required placeholder="Enter key; never shown again"/></label>
        <label>MSG91 Flow ID<input value={form.flow_id} onChange={(e) => edit('flow_id', e.target.value)} required autoComplete="off"/></label>
        <label>Registered sender ID<input value={form.sender_id} onChange={(e) => edit('sender_id', e.target.value)} required autoComplete="off"/></label>
        <label>Approved DLT content-template ID<input value={form.dlt_template_id} onChange={(e) => edit('dlt_template_id', e.target.value)} required autoComplete="off"/></label>
        <label className="smsw-full">Exact approved DLT content<textarea value={form.dlt_content} onChange={(e) => edit('dlt_content', e.target.value)} required maxLength={1000}/><small>Use the exact fixed text and DLT markers copied from your approved provider record.</small></label>
        <label className="smsw-full">Exact MSG91 Flow message text<textarea value={form.flow_content} onChange={(e) => edit('flow_content', e.target.value)} required maxLength={1000}/><small>Use the same static text with matching ##VAR1## / ##VAR2## placeholders.</small></label>
        <label className="smsw-check smsw-full"><input type="checkbox" checked={form.dlt_approved} onChange={(e) => edit('dlt_approved', e.target.checked)}/> I verified this exact content and active Flow against the approved provider records.</label>
        <label className="smsw-check smsw-full"><input type="checkbox" checked={form.replace_existing} onChange={(e) => edit('replace_existing', e.target.checked)}/> Replace existing backend SMS configuration if values are already set.</label>
        <div className="smsw-form-actions smsw-full"><button disabled={saving || !form.dlt_approved}>{saving ? 'Saving securely…' : 'Save backend settings'}</button><small>SMS mode remains simulation. A backend restart is required before validation can read new values.</small></div>
      </form>
    </section>

    <section className="smsw-card"><div className="smsw-card-title"><div><span>STEP 5 · NO NETWORK SEND</span><h3>Check configuration</h3><p>{checkedAt ? `Last checked ${new Date(checkedAt).toLocaleString()}.` : 'Run this after configuring and restarting the backend.'}</p></div><button onClick={runCheck} disabled={checking}>{checking ? 'Checking…' : 'Check Configuration'}</button></div>
      <div className="smsw-checks">{Object.entries(checkLabels).map(([key, label]) => <div key={key}><i className={status?.checks?.[key] ? 'good' : 'pending'}/><span>{label}</span><b>{status?.checks?.[key] ? 'Pass' : 'Pending'}</b></div>)}</div>
      <p className="smsw-inline-note">Flow endpoint: <code>{status?.flow_endpoint || 'https://control.msg91.com/api/v5/flow'}</code>. Configuration validation does not authenticate with MSG91 and never sends a message.</p>
      {status?.template_mapping?.errors?.map((item) => <p className="smsw-inline-error" key={item}>{item}</p>)}
    </section>

    <section className="smsw-card"><div className="smsw-card-title"><div><span>STEP 6 · ONE RECIPIENT</span><h3>Test SMS</h3><p>Only a number matching a consent-enabled account can be tested. One send attempt per minute; test messages are not automatically retried.</p></div></div>
      <div className="smsw-test-form"><label>Opted-in test mobile number<input type="tel" autoComplete="off" value={testMobile} onChange={(e) => { setTestMobile(e.target.value); setPreview(null); setConsentConfirmed(false); setSendConfirmed(false) }} placeholder="+91…"/></label><button type="button" onClick={previewTest} disabled={!testMobile.trim()}>Preview exact SMS</button></div>
      {preview && <div className="smsw-test-preview"><small>Preview for {preview.recipient_masked}</small><p>{preview.message}</p><b>{preview.consent_enabled ? 'Matching app account has SMS consent enabled.' : 'Consent not verified.'}</b><label className="smsw-check"><input type="checkbox" checked={consentConfirmed} onChange={(e) => setConsentConfirmed(e.target.checked)}/> I confirm the test recipient opted in to receive SMS.</label><label className="smsw-check"><input type="checkbox" checked={sendConfirmed} onChange={(e) => setSendConfirmed(e.target.checked)}/> Send exactly one test SMS to the masked number shown above.</label><button type="button" onClick={sendTest} disabled={sending || !preview.configuration_ready || !consentConfirmed || !sendConfirmed}>{sending ? 'Sending one test…' : 'Send one test SMS'}</button></div>}
      {status?.latest_test && <p className="smsw-inline-note">Latest attempt to {status.latest_test.phone_masked}: <b>{status.latest_test.status}</b> · {status.latest_test.provider_response} · {status.latest_test.created_at ? new Date(status.latest_test.created_at).toLocaleString() : ''}</p>}
    </section>

    <section className="smsw-card smsw-activate"><div><span>EXPLICIT STEP · NEVER AUTOMATIC</span><h3>Activate live delivery</h3><p>Activation writes SMS_MODE=msg91 only after local checks pass, one test is accepted, and queued simulation notifications are cleared. Restart the backend to apply it.</p></div><button onClick={activate} disabled={!status?.ready_for_live || status?.latest_test?.status !== 'accepted' || status?.queued_notification_count > 0}>Activate live SMS</button></section>
    <p className="smsw-footnote">MSG91 may report acceptance before handset delivery. Delivery receipts are not configured by this wizard. Recheck DLT and sender status in your provider portal.</p>
  </div>
}
