import { useEffect, useMemo, useState } from 'react'
import { api } from '../services/api'
import MapSelectionPanel from './MapSelectionPanel'
import './GeospatialWorkspace.css'

const INITIAL = {
  lat: '12.88', lon: '74.84', radius_m: '2500',
  before_start: '2024-01-01', before_end: '2024-03-31',
  after_start: '2025-01-01', after_end: '2025-03-31',
}

export default function GeospatialWorkspace({ reports = [], initialReportId = '', onOpenReport }) {
  const mappedReports = useMemo(() => reports.filter((report) => report.latitude !== null && report.latitude !== undefined && report.longitude !== null && report.longitude !== undefined && Number.isFinite(Number(report.latitude)) && Number.isFinite(Number(report.longitude))), [reports])
  const initialReport = mappedReports.find((report) => String(report.id) === String(initialReportId))
  const [form, setForm] = useState(() => initialReport ? { ...INITIAL, lat: String(initialReport.latitude), lon: String(initialReport.longitude) } : INITIAL)
  const [reportLocationId, setReportLocationId] = useState(initialReport ? String(initialReport.id) : '')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!initialReport) return
    setForm((current) => ({ ...current, lat: String(initialReport.latitude), lon: String(initialReport.longitude) }))
    setReportLocationId(String(initialReport.id))
    setResult(null)
  }, [initialReportId, initialReport?.id])

  const update = (event) => { setForm((current) => ({ ...current, [event.target.name]: event.target.value })); setResult(null); setError('') }
  const selectMapLocation = (lat, lon) => { setForm((current) => ({ ...current, lat: lat.toFixed(6), lon: lon.toFixed(6) })); setReportLocationId(''); setResult(null); setError('') }
  const latitude = Number(form.lat)
  const longitude = Number(form.lon)
  const mapCenter = Number.isFinite(latitude) && Number.isFinite(longitude) && latitude >= -90 && latitude <= 90 && longitude >= -180 && longitude <= 180 ? [latitude, longitude] : [12.88, 74.84]
  const chooseReport = (event) => {
    setReportLocationId(event.target.value)
    const report = mappedReports.find((item) => String(item.id) === event.target.value)
    if (report) { setForm((current) => ({ ...current, lat: String(report.latitude), lon: String(report.longitude) })); setResult(null); setError('') }
  }
  const compare = async (event) => {
    event.preventDefault()
    setLoading(true)
    setError('')
    setResult(null)
    try {
      const response = await api.getGeeChangeDetection({ ...form, report_id: reportLocationId ? Number(reportLocationId) : undefined, lat: Number(form.lat), lon: Number(form.lon), radius_m: Number(form.radius_m) })
      if (!response.available) setError(response.message || 'Satellite observations are unavailable for this comparison.')
      else setResult(response)
    } catch (requestError) {
      setError(requestError.message || 'Could not reach the Earth Engine comparison service.')
    } finally {
      setLoading(false)
    }
  }

  return <div className="geo-workspace">
    <header className="geo-intro"><span>EARTH ENGINE · COPERNICUS SENTINEL‑2</span><h2>Satellite change detection</h2><p>Compare cloud-masked satellite observations and vegetation index for a selected report location and date range.</p></header>
    <form className="geo-controls" onSubmit={compare}>
      <label className="geo-report-select">Use report location <select value={reportLocationId} onChange={chooseReport}><option value="">Enter coordinates manually</option>{mappedReports.map((report) => <option key={report.id} value={report.id}>Report #{report.id} · {report.title}</option>)}</select></label>
      <label>Latitude<input name="lat" type="number" min="-90" max="90" step="any" required value={form.lat} onChange={update}/></label>
      <label>Longitude<input name="lon" type="number" min="-180" max="180" step="any" required value={form.lon} onChange={update}/></label>
      <label>Radius (m)<input name="radius_m" type="number" min="250" max="10000" step="250" required value={form.radius_m} onChange={update}/></label>
      <fieldset><legend>Before observation period</legend><label>From<input name="before_start" type="date" required value={form.before_start} onChange={update}/></label><label>To<input name="before_end" type="date" required value={form.before_end} onChange={update}/></label></fieldset>
      <fieldset><legend>After observation period</legend><label>From<input name="after_start" type="date" required value={form.after_start} onChange={update}/></label><label>To<input name="after_end" type="date" required value={form.after_end} onChange={update}/></label></fieldset>
      <button className="geo-submit" type="submit" disabled={loading}>{loading ? <><i/> Requesting real satellite observations…</> : 'Compare observations'}</button>
    </form>
    {error && <div className="geo-message" role="alert"><b>Comparison unavailable</b><p>{error}</p><small>Check Earth Engine credentials, project access, and date ranges. No substitute imagery or estimates are shown.</small></div>}
    {result && <div className="geo-result-meta"><span><b>Dataset</b>{result.dataset}</span><span><b>Before scenes</b>{result.before.scene_count} · {result.before.first_observation_date || result.before.start_date} – {result.before.last_observation_date || result.before.end_date}</span><span><b>After scenes</b>{result.after.scene_count} · {result.after.first_observation_date || result.after.start_date} – {result.after.last_observation_date || result.after.end_date}</span><span><b>Native resolution</b>{result.native_resolution_m} m</span></div>}
    {result && <section className="geo-interpretation"><h3>Observed change indicators</h3><div><span>Mean NDVI before <b>{result.before.mean_ndvi ?? 'Unavailable'}</b></span><span>Mean NDVI after <b>{result.after.mean_ndvi ?? 'Unavailable'}</b></span><span>Mean NDVI change <b>{result.ndvi_change.mean_delta ?? 'Unavailable'}</b></span><span>Area with |ΔNDVI| &gt; {result.ndvi_change.threshold}<b>{result.ndvi_change.affected_area_hectares} ha</b></span></div><p>{result.interpretation_limit}</p></section>}
    <MapSelectionPanel reports={reports} center={mapCenter} result={result} form={form} onOpenReport={onOpenReport} onSelectLocation={selectMapLocation}/>
    <p className="geo-disclaimer">Satellite layers are separate from citizen-uploaded photos and EXIF metadata. NDVI differences can reflect seasonality, cloud conditions, land management, or sensor effects. They are screening context only and do not prove an incident or its cause.</p>
  </div>
}

