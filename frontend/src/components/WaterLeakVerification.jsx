import { useEffect, useMemo, useState } from 'react'
import { api } from '../services/api'
import MapView from './MapView'
import PhotoMetadataPanel from './PhotoMetadataPanel'
import { SecureMedia, SecureMediaLink } from './SecureMedia'
import './WaterLeakVerification.css'

const STATUS = [
  ['suspected_leakage', 'Suspected Leakage'],
  ['infrastructure_records_check_pending', 'Infrastructure Records Check Pending'],
  ['infrastructure_records_verified', 'Infrastructure Records Verified'],
  ['field_inspection_required', 'Field Inspection Required'],
  ['field_inspection_completed', 'Field Inspection Completed'],
  ['acoustic_test_pending', 'Acoustic Test Pending'],
  ['acoustic_test_completed', 'Acoustic Test Completed'],
  ['pressure_test_pending', 'Pressure Test Pending'],
  ['pressure_test_completed', 'Pressure Test Completed'],
  ['leakage_confirmed', 'Leakage Confirmed'],
  ['leakage_not_confirmed', 'Leakage Not Confirmed'],
  ['repair_assigned', 'Repair Assigned'],
  ['repair_in_progress', 'Repair In Progress'],
  ['repair_completed', 'Repair Completed'],
  ['closure_verified', 'Closure Verified'],
  ['closed', 'Closed'],
]
const METHOD = [
  ['', 'Choose verification method'],
  ['field_inspection', 'Field inspection'],
  ['infrastructure_records', 'Utility infrastructure records'],
  ['acoustic_test', 'Acoustic testing'],
  ['pressure_test', 'Pressure testing'],
  ['uploaded_evidence', 'Uploaded evidence review'],
  ['satellite_observation', 'Satellite observation (supporting only)'],
]
const label = (value) => STATUS.find(([key]) => key === value)?.[1] || value?.replaceAll('_', ' ') || 'Not recorded'

function localDate(daysAgo = 0) {
  const date = new Date()
  date.setDate(date.getDate() - daysAgo)
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
}

export default function WaterLeakVerification({ complaint, satellite }) {
  const [workflow, setWorkflow] = useState({ status: 'suspected_leakage', history: [], evidence: [] })
  const [satelliteData, setSatelliteData] = useState(satellite || { loading: true })
  const [screeningDates, setScreeningDates] = useState(() => ({ start_date: localDate(90), end_date: localDate(1) }))
  const [screeningRadius, setScreeningRadius] = useState(250)
  const [screening, setScreening] = useState(null)
  const [screeningBusy, setScreeningBusy] = useState(false)
  const [screeningSaveBusy, setScreeningSaveBusy] = useState(false)
  const [screeningRecorded, setScreeningRecorded] = useState(false)
  const [screeningError, setScreeningError] = useState('')
  const [status, setStatus] = useState('suspected_leakage')
  const [method, setMethod] = useState('field_inspection')
  const [result, setResult] = useState('')
  const [findings, setFindings] = useState('')
  const [inspectionDate, setInspectionDate] = useState('')
  const [inspector, setInspector] = useState('')
  const [inspectionGps, setInspectionGps] = useState('')
  const [visibleWater, setVisibleWater] = useState('')
  const [inspectionNotes, setInspectionNotes] = useState('')
  const [inspectorRemarks, setInspectorRemarks] = useState('')
  const [nearbyPipeNotes, setNearbyPipeNotes] = useState('')
  const [source, setSource] = useState('')
  const [equipment, setEquipment] = useState('')
  const [testDate, setTestDate] = useState('')
  const [testTechnician, setTestTechnician] = useState('')
  const [testLocation, setTestLocation] = useState('')
  const [testReadings, setTestReadings] = useState('')
  const [testUnits, setTestUnits] = useState('')
  const [acousticRemarks, setAcousticRemarks] = useState('')
  const [testDuration, setTestDuration] = useState('')
  const [pressureRemarks, setPressureRemarks] = useState('')
  const [initialPressure, setInitialPressure] = useState('')
  const [finalPressure, setFinalPressure] = useState('')
  const [pressureUnit, setPressureUnit] = useState('kPa')
  const [finalExplanation, setFinalExplanation] = useState('')
  const [files, setFiles] = useState([])
  const [nearby, setNearby] = useState({ loading: true, features: [] })
  const [selectedEvidence, setSelectedEvidence] = useState([])
  const [selectedSupport, setSelectedSupport] = useState([])
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [exportBusy, setExportBusy] = useState(false)
  const [exportError, setExportError] = useState('')

  const refresh = async () => setWorkflow(await api.getWaterLeakVerification(complaint.id))
  useEffect(() => { refresh().catch((error) => setMessage(error.message)) }, [complaint.id])
  useEffect(() => { api.getNearbyUtilityInfrastructure(complaint.id).then(setNearby).catch((error) => setNearby({ available: false, message: error.message, features: [] })) }, [complaint.id])
  useEffect(() => {
    setStatus('suspected_leakage'); setMethod('field_inspection'); setResult('')
    setFindings(''); setInspectionDate(''); setInspector(''); setInspectionGps(''); setVisibleWater(''); setInspectionNotes(''); setInspectorRemarks(''); setNearbyPipeNotes(''); setSource(''); setEquipment('')
    setTestDate(''); setTestTechnician(''); setTestLocation(''); setTestReadings(''); setTestUnits(''); setAcousticRemarks(''); setTestDuration(''); setPressureRemarks(''); setInitialPressure(''); setFinalPressure(''); setFinalExplanation('')
    setFiles([]); setSelectedEvidence([]); setSelectedSupport([]); setMessage('')
    setScreening(null); setScreeningError(''); setScreeningDates({ start_date: localDate(90), end_date: localDate(1) }); setScreeningRecorded(false)
  }, [complaint.id])
  useEffect(() => {
    if (satellite) { setSatelliteData(satellite); return undefined }
    if (complaint.latitude == null || complaint.longitude == null) { setSatelliteData({ available: false, message: 'Report coordinates are unavailable.' }); return undefined }
    let active = true
    setSatelliteData({ loading: true })
    api.getGeeOverlay(Number(complaint.latitude), Number(complaint.longitude)).then((data) => { if (active) setSatelliteData(data) }).catch((error) => { if (active) setSatelliteData({ available: false, message: error.message }) })
    return () => { active = false }
  }, [complaint.id, complaint.latitude, complaint.longitude, satellite])
  const candidates = useMemo(() => workflow.history.filter((item) => (item.method === 'field_inspection' && item.status === 'field_inspection_completed') || ((item.method === 'acoustic_test' && item.status === 'acoustic_test_completed' && item.acoustic_test_result === 'Pass' && item.acoustic_measured_readings && item.acoustic_units) || (item.method === 'pressure_test' && item.status === 'pressure_test_completed' && item.pressure_test_result === 'Pass' && item.initial_pressure != null && item.final_pressure != null && item.initial_pressure_unit))), [workflow.history])
  const hasField = selectedSupport.some((id) => candidates.some((item) => item.id === id && item.method === 'field_inspection' && item.status === 'field_inspection_completed' && item.result && item.evidence_ids?.length))
  const hasPassingTest = selectedSupport.some((id) => candidates.some((item) => item.id === id && ((item.method === 'acoustic_test' && item.status === 'acoustic_test_completed' && item.acoustic_test_result === 'Pass' && item.acoustic_measured_readings && item.acoustic_units) || (item.method === 'pressure_test' && item.status === 'pressure_test_completed' && item.pressure_test_result === 'Pass' && item.initial_pressure != null && item.final_pressure != null && item.initial_pressure_unit))))

  const runScreening = async (event) => {
    event.preventDefault()
    setScreeningBusy(true); setScreeningError(''); setScreening(null)
    try {
      const result = await api.analyzeWaterLeak({
        lat: Number(complaint.latitude), lon: Number(complaint.longitude),
        radius_m: Number(screeningRadius), ...screeningDates,
      })
      setScreening(result); setScreeningRecorded(false)
    } catch (error) { setScreeningError(error.message || 'Satellite screening could not be completed.') }
    finally { setScreeningBusy(false) }
  }

  const recordScreening = async () => {
    if (!screening) return
    setScreeningSaveBusy(true); setScreeningError('')
    const indicators = screening.indicator_values || {}
    const findings = [
      `Earth Engine surface-anomaly screening outcome: ${screening.outcome}.`,
      `Period: ${screeningDates.start_date} to ${screeningDates.end_date}; comparison baseline: ${screening.baseline_range?.start} to ${screening.baseline_range?.end}; radius: ${screeningRadius} m.`,
      `Potential surface areas: ${screening.suspicious_area_count || 0}.`,
      `Indicators: Sentinel-1 VV ${indicators.sentinel1_vv_change_db ?? 'unavailable'} dB; VH ${indicators.sentinel1_vh_change_db ?? 'unavailable'} dB; Sentinel-2 NDMI ${indicators.sentinel2_ndmi_change ?? 'unavailable'}; NDWI ${indicators.sentinel2_ndwi_change ?? 'unavailable'}; NDVI ${indicators.sentinel2_ndvi_change ?? 'unavailable'}.`,
      `Coverage: ${JSON.stringify(screening.availability || {})}.`,
      `Limitations: ${screening.limitations || ''} ${screening.disclaimer || ''}`,
    ].join('\n').slice(0, 4000)
    try {
      const updated = await api.addWaterLeakVerification(complaint.id, {
        status: workflow.status || 'suspected_leakage', method: 'satellite_observation',
        result: String(screening.outcome || '').slice(0, 30), findings,
      })
      setWorkflow(updated); setScreeningRecorded(true)
    } catch (error) { setScreeningError(error.message || 'Could not add screening results to the verification history.') }
    finally { setScreeningSaveBusy(false) }
  }

  const upload = async () => {
    if (!files.length) return
    setBusy(true); setMessage('')
    try {
      const uploaded = []
      for (const file of files) uploaded.push(await api.uploadWaterInspectionPhoto(complaint.id, file))
      setWorkflow((current) => ({ ...current, evidence: [...current.evidence, ...uploaded] }))
      setSelectedEvidence((current) => [...new Set([...current, ...uploaded.map((item) => item.id)])])
      setFiles([])
      const input = document.getElementById(`leak-inspection-file-${complaint.id}`)
      if (input) input.value = ''
      setMessage(`${uploaded.length} inspection photo${uploaded.length === 1 ? '' : 's'} uploaded and attached to this report.`)
    } catch (error) { setMessage(error.message || 'Could not upload the inspection photo.') }
    finally { setBusy(false) }
  }

  const submit = async (event) => {
    event.preventDefault()
    setBusy(true); setMessage('')
    try {
      const updated = await api.addWaterLeakVerification(complaint.id, {
        status, method: method || null, result: result || null, findings,
        inspection_date: inspectionDate ? new Date(inspectionDate).toISOString() : null,
        inspector_name: inspector || null, infrastructure_source: source || null,
        inspection_gps_latitude: inspectionGps ? Number(inspectionGps.split(',')[0]) : null,
        inspection_gps_longitude: inspectionGps ? Number(inspectionGps.split(',')[1]) : null,
        visible_water_accumulation: visibleWater === '' ? null : visibleWater === 'yes',
        inspection_notes: inspectionNotes || null, inspector_remarks: inspectorRemarks || null,
        nearby_pipe_observations: nearbyPipeNotes || null,
        acoustic_test_date: method === 'acoustic_test' && testDate ? new Date(testDate).toISOString() : null,
        acoustic_technician_name: method === 'acoustic_test' ? testTechnician : null,
        acoustic_equipment_used: method === 'acoustic_test' ? equipment : null,
        acoustic_test_location: method === 'acoustic_test' ? testLocation : null,
        acoustic_test_result: method === 'acoustic_test' ? result : null,
        acoustic_measured_readings: method === 'acoustic_test' ? testReadings : null,
        acoustic_units: method === 'acoustic_test' ? testUnits : null,
        acoustic_remarks: method === 'acoustic_test' ? acousticRemarks : null,
        pressure_test_date: method === 'pressure_test' && testDate ? new Date(testDate).toISOString() : null,
        pressure_technician_name: method === 'pressure_test' ? testTechnician : null,
        pressure_test_duration: method === 'pressure_test' ? testDuration : null,
        initial_pressure: method === 'pressure_test' && initialPressure !== '' ? Number(initialPressure) : null,
        initial_pressure_unit: method === 'pressure_test' ? pressureUnit : null,
        final_pressure: method === 'pressure_test' && finalPressure !== '' ? Number(finalPressure) : null,
        final_pressure_unit: method === 'pressure_test' ? pressureUnit : null,
        pressure_test_result: method === 'pressure_test' ? result : null,
        pressure_remarks: method === 'pressure_test' ? pressureRemarks : null,
        final_decision_explanation: status === 'leakage_confirmed' || status === 'leakage_not_confirmed' ? finalExplanation : null,
        equipment_details: equipment || null, evidence_ids: selectedEvidence,
        supporting_verification_ids: selectedSupport,
      })
      setWorkflow(updated); setFindings(''); setResult(''); setMessage('Verification entry recorded in the audit history.')
    } catch (error) { setMessage(error.message || 'Could not record this verification stage.') }
    finally { setBusy(false) }
  }

  const toggle = (setter, id) => setter((current) => current.includes(id) ? current.filter((value) => value !== id) : [...current, id])
  const downloadInspectionFile = async (download) => {
    setExportBusy(true); setExportError('')
    try { await download() }
    catch (error) { setExportError(error.message || 'Could not download the inspection file.') }
    finally { setExportBusy(false) }
  }
  return <section className="water-verify" aria-label="Water leakage verification">
    <header className="water-verify-head"><div><span className="water-verify-kicker">Physical verification workflow</span><h3>Water leakage verification</h3><p>Satellite and AI indicators are contextual evidence only. They cannot confirm an underground leak.</p></div><span className="water-verify-current">{label(workflow.status)}</span></header>
    <div className="water-inspection-exports"><b>Inspection exports</b><div><button type="button" disabled={exportBusy} onClick={() => downloadInspectionFile(() => api.downloadWaterPhotoMetadata(complaint.id))}>Photo metadata JSON</button><button type="button" disabled={exportBusy} onClick={() => downloadInspectionFile(() => api.downloadWaterInspectionExport(complaint.id, 'csv'))}>Inspection CSV</button><button type="button" disabled={exportBusy} onClick={() => downloadInspectionFile(() => api.downloadWaterInspectionExport(complaint.id, 'geojson'))}>Inspection GeoJSON</button><button type="button" disabled={exportBusy} onClick={() => downloadInspectionFile(() => api.downloadAdminReport(complaint.id))}>Inspection PDF</button></div>{exportError && <small role="alert">{exportError}</small>}</div>

    <div className="water-verify-grid">
      <section className="water-verify-card"><h4>Suspected location</h4><p>{complaint.address || 'Report location'}<br/><code>{Number(complaint.latitude).toFixed(6)}, {Number(complaint.longitude).toFixed(6)}</code></p><small>Utility pipeline records are not connected unless referenced by an authorized inspector below.</small></section>
      <section className="water-verify-card water-verify-satellite"><h4>Satellite observations · supporting only</h4>{satelliteData?.loading ? <p>Loading Earth Engine observation…</p> : satelliteData?.available ? <><p>{satelliteData.dataset || 'Sentinel‑2'} · {satelliteData.start_date} to {satelliteData.end_date}</p><p>Possible surface moisture indicator: {satelliteData.water_tile_url ? 'available' : 'unavailable'}</p></> : <p>{satelliteData?.message || 'No satellite observation available for this report.'}</p>}<small>Satellite imagery cannot reliably confirm an underground pipe leak. Verification requires field inspection, utility infrastructure records, acoustic or pressure testing, and supporting evidence.</small></section>
    </div>

    <section className="water-verify-card water-leak-screening">
      <div className="water-screening-heading"><div><h4>Earth Engine surface-anomaly screening</h4><p>Compare dry-weather Sentinel-1 radar and Sentinel-2 surface indicators with the same dates from the previous year. A potential anomaly can guide follow-up but cannot confirm or rule out a buried pipe leak.</p></div><span>Screening only</span></div>
      <form className="water-screening-form" onSubmit={runScreening}>
        <label>Period start<input type="date" required max={localDate()} value={screeningDates.start_date} onChange={(event) => { setScreeningDates((value) => ({ ...value, start_date: event.target.value })); setScreening(null) }}/></label>
        <label>Period end<input type="date" required max={localDate()} value={screeningDates.end_date} onChange={(event) => { setScreeningDates((value) => ({ ...value, end_date: event.target.value })); setScreening(null) }}/></label>
        <label>Search radius<select value={screeningRadius} onChange={(event) => { setScreeningRadius(Number(event.target.value)); setScreening(null) }}><option value={100}>100 m</option><option value={250}>250 m</option><option value={500}>500 m</option><option value={1000}>1 km</option></select></label>
        <button type="submit" disabled={screeningBusy || !Number.isFinite(Number(complaint.latitude)) || !Number.isFinite(Number(complaint.longitude))}>{screeningBusy ? 'Screening satellite observations…' : 'Run surface screening'}</button>
      </form>
      {screeningError && <p className="water-verify-message" role="alert">{screeningError}</p>}
      {screening && <div className="water-screening-result" role="status">
        <div className={`water-screening-outcome ${screening.outcome === 'Potential anomaly detected' ? 'has-anomaly' : ''}`}><b>{screening.outcome}</b><span>{screening.suspicious_area_count || 0} potential surface area(s)</span></div>
        <p>{screening.limitations} {screening.disclaimer}</p>
        {screening.insufficient_data_reasons?.length > 0 && <div><b>Why the analysis is limited</b><ul>{screening.insufficient_data_reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul></div>}
        {screening.indicator_values && Object.keys(screening.indicator_values).length > 0 && <dl className="water-screening-indicators">
          <div><dt>Sentinel-1 VV change</dt><dd>{screening.indicator_values.sentinel1_vv_change_db} dB</dd></div>
          <div><dt>Sentinel-1 VH change</dt><dd>{screening.indicator_values.sentinel1_vh_change_db} dB</dd></div>
          <div><dt>Sentinel-2 NDMI change</dt><dd>{screening.indicator_values.sentinel2_ndmi_change}</dd></div>
          <div><dt>Sentinel-2 NDWI change</dt><dd>{screening.indicator_values.sentinel2_ndwi_change}</dd></div>
          <div><dt>Sentinel-2 NDVI change</dt><dd>{screening.indicator_values.sentinel2_ndvi_change}</dd></div>
        </dl>}
        {screening.availability && <div className="water-screening-coverage"><b>Valid dry-weather observations</b><span>Sentinel-1: {screening.availability.sentinel1?.baseline_observations || 0} baseline / {screening.availability.sentinel1?.period_observations || 0} period</span><span>Sentinel-2: {screening.availability.sentinel2?.baseline_observations || 0} baseline / {screening.availability.sentinel2?.period_observations || 0} period</span><span>Rainfall records: {screening.availability.rainfall?.valid_daily_records || 0}</span></div>}
        {screening.evidence_summary && <p>{screening.evidence_summary}</p>}
        {screening.alternative_data_source && <p className="water-screening-next"><b>Next verification step:</b> {screening.alternative_data_source}</p>}
        {screening.overlay_tile_url && <div className="water-screening-map"><MapView center={[Number(complaint.latitude), Number(complaint.longitude)]} zoom={14} maxZoom={19} satelliteMaxZoom={14} satelliteTileUrl={screening.overlay_tile_url} satelliteAttribution="Potential surface anomaly screening · Google Earth Engine" selectedLocation={[Number(complaint.latitude), Number(complaint.longitude)]} height="300px"/></div>}
        <button type="button" className="water-screening-save" disabled={screeningSaveBusy || screeningRecorded} onClick={recordScreening}>{screeningRecorded ? 'Screening saved in verification history' : screeningSaveBusy ? 'Saving screening…' : 'Record screening as supporting evidence'}</button>
      </div>}
    </section>

    <section className="water-verify-card water-infrastructure-card"><h4>Utility infrastructure proximity ? context only</h4>{nearby.loading ? <p>Checking imported utility records?</p> : !nearby.available ? <p>{nearby.message || 'No utility network is loaded. Import utility GeoJSON (WGS84).'}</p> : nearby.features.length ? <><div className="water-gis-datasets"><b>Active imported datasets</b>{nearby.datasets.map((dataset) => <span key={dataset.id}>{dataset.name} ? {dataset.feature_count} features ? {dataset.crs}</span>)}</div><p>Nearby assets around report GPS ({Number(complaint.latitude).toFixed(6)}, {Number(complaint.longitude).toFixed(6)}), within {nearby.radius_meters} m:</p><div className="water-nearby-map"><MapView center={[Number(complaint.latitude), Number(complaint.longitude)]} zoom={15} maxZoom={19} geoJsonLayers={[{ id: `nearby-${complaint.id}`, data: { type: 'FeatureCollection', features: nearby.features.map((item) => ({ type: 'Feature', properties: { ...item.properties, asset_type: item.asset_category, dataset_name: item.dataset_name, distance_meters: item.distance_meters }, geometry: item.geometry })) } }]} selectedLocation={[Number(complaint.latitude), Number(complaint.longitude)]} height="320px"/></div><div className="water-infrastructure-list">{nearby.features.map((feature, index) => <article key={`${feature.dataset_id}-${feature.feature_index}-${index}`}><b>{feature.asset_category.replaceAll('_', ' ')}</b><span>{feature.dataset_name} ? {feature.geometry_type} ? approximately {feature.distance_meters} m from report location</span><small>Source: {feature.source}</small><pre>{JSON.stringify(feature.properties, null, 2)}</pre></article>)}</div><small>{nearby.interpretation}</small></> : <p>No nearby utility infrastructure found. {nearby.interpretation}</p>}</section>

      <section className="water-verify-card"><h4>Uploaded report evidence</h4>{(workflow.evidence.length || complaint.image_path || complaint.video_path) ? <div className="water-evidence-list">{complaint.image_path && <div className="water-evidence-item"><SecureMediaLink path={complaint.image_path}><SecureMedia path={complaint.image_path} alt="Original report evidence photograph"/></SecureMediaLink><span>Original report photograph<small>{complaint.photo_datetime_original || complaint.created_at}{complaint.photo_gps_latitude != null ? ` · EXIF GPS ${complaint.photo_gps_latitude}, ${complaint.photo_gps_longitude}` : ''} · metadata is supporting only</small></span></div>}{complaint.video_path && <div className="water-evidence-item"><SecureMediaLink path={complaint.video_path}><SecureMedia path={complaint.video_path} as="video" controls preload="metadata"/></SecureMediaLink><span>Original report video</span></div>}{workflow.evidence.map((item) => <div key={item.id} className="water-evidence-item"><SecureMediaLink path={item.file_path}>{item.media_type === 'image' ? <SecureMedia path={item.file_path} alt={item.original_filename}/> : item.media_type === 'video' ? <SecureMedia path={item.file_path} as="video" controls preload="metadata"/> : item.original_filename}</SecureMediaLink><span>{item.description || item.original_filename}<small>{item.uploaded_by === 'inspector' ? 'Inspector upload' : 'Report submitter'} · {new Date(item.submitted_at).toLocaleString()}</small></span></div>)}</div> : <p className="water-verify-muted">No uploaded evidence is recorded for this report.</p>}</section>

    <section className="water-verify-card"><h4>Photo metadata and image location</h4><p className="water-verify-muted">EXIF is supporting metadata only. A photo’s camera GPS is not treated as the leak location; the reported incident point, EXIF location, and manually selected photo location remain separate.</p>
      {complaint.image_path && <PhotoMetadataPanel complaintId={complaint.id} filePath={complaint.image_path} filename={complaint.photo_original_filename || complaint.image_path.split(/[\\/]/).pop()} metadata={complaint.photo_metadata} metadataStatus={complaint.photo_metadata_status} metadataError={complaint.photo_metadata_error} fileSizeBytes={complaint.photo_file_size_bytes} mimeType={complaint.photo_mime_type} sha256={complaint.photo_sha256} sha256Current={workflow.original_image_integrity?.sha256_current} integrityStatus={workflow.original_image_integrity?.status} uploadedAt={complaint.photo_uploaded_at || complaint.created_at} extractedAt={complaint.photo_metadata_extracted_at} manualLatitude={complaint.photo_manual_latitude} manualLongitude={complaint.photo_manual_longitude} reportLocation={[complaint.latitude, complaint.longitude]} deviceLocation={complaint.device_gps_latitude != null && complaint.device_gps_longitude != null ? [complaint.device_gps_latitude, complaint.device_gps_longitude] : null}/>}
      {workflow.evidence.filter((item) => item.media_type === 'image').map((item) => <PhotoMetadataPanel key={item.id} complaintId={complaint.id} evidenceId={item.id} filePath={item.file_path} filename={item.original_filename} metadata={item.metadata_json} metadataStatus={item.metadata_status} metadataError={item.metadata_error} fileSizeBytes={item.file_size_bytes} mimeType={item.mime_type} sha256={item.sha256} sha256Current={item.sha256_current} integrityStatus={item.integrity_status} uploadedAt={item.submitted_at} extractedAt={item.metadata_extracted_at} manualLatitude={item.manual_latitude} manualLongitude={item.manual_longitude} reportLocation={[complaint.latitude, complaint.longitude]}/>)}
      {!complaint.image_path && !workflow.evidence.some((item) => item.media_type === 'image') && <p className="water-verify-muted">No image evidence is available for metadata extraction.</p>}
    </section>

    <form className="water-verify-form" onSubmit={submit}>
      <h4>Record a verification stage</h4>
      <div className="water-form-grid"><label>Verification status<select value={status} onChange={(event) => { setStatus(event.target.value); if (event.target.value === 'leakage_confirmed') { setMethod('acoustic_pressure'); setResult('positive') } }}>{STATUS.map(([key, value]) => <option key={key} value={key}>{value}</option>)}</select></label><label>Evidence category<select value={method} onChange={(event) => setMethod(event.target.value)}>{METHOD.map(([key, value]) => <option key={key} value={key}>{value}</option>)}</select></label></div>
      {method === 'field_inspection' && <>
        <div className="water-form-grid"><label>Inspection date/time<input required type="datetime-local" value={inspectionDate} onChange={(event) => setInspectionDate(event.target.value)}/></label><label>Inspector name<input required maxLength="120" value={inspector} onChange={(event) => setInspector(event.target.value)} placeholder="Inspector or utility staff"/></label></div><label>Inspection result<select required value={result} onChange={(event) => setResult(event.target.value)}><option value="">Select observed result</option><option value="Suspected leakage">Suspected leakage</option><option value="Leak observed">Leak observed</option><option value="No leak observed">No leak observed</option><option value="Inconclusive">Inconclusive</option></select></label>
        <label>Inspection photographs (select multiple)<input id={`leak-inspection-file-${complaint.id}`} type="file" multiple accept="image/jpeg,image/png,image/webp,image/tiff,image/heic,image/heif,.jpg,.jpeg,.png,.webp,.tif,.tiff,.heic,.heif" onChange={(event) => setFiles(Array.from(event.target.files || []))}/></label><div className="water-form-grid"><label>Inspection GPS (latitude, longitude)<input value={inspectionGps} onChange={(event) => setInspectionGps(event.target.value)} placeholder="12.9716, 77.5946"/></label><label>Visible water accumulation<select value={visibleWater} onChange={(event) => setVisibleWater(event.target.value)}><option value="">Not recorded</option><option value="yes">Observed</option><option value="no">Not observed</option></select></label></div><label>Nearby infrastructure observations<textarea rows="2" value={nearbyPipeNotes} onChange={(event) => setNearbyPipeNotes(event.target.value)}/></label><label>Inspection notes<textarea rows="2" value={inspectionNotes} onChange={(event) => setInspectionNotes(event.target.value)}/></label><label>Inspector remarks<textarea rows="2" value={inspectorRemarks} onChange={(event) => setInspectorRemarks(event.target.value)}/></label><button type="button" className="water-upload-button" disabled={busy || !files.length} onClick={upload}>{busy ? 'Saving…' : `Upload ${files.length || ''} inspection photo${files.length === 1 ? '' : 's'}`}</button>
        {!!workflow.evidence.filter((item) => item.media_type === 'image' && item.uploaded_by === 'inspector').length && <fieldset className="water-evidence-select"><legend>Attach inspection photos to this inspection</legend>{workflow.evidence.filter((item) => item.media_type === 'image' && item.uploaded_by === 'inspector').map((item) => <label key={item.id}><input type="checkbox" checked={selectedEvidence.includes(item.id)} onChange={() => toggle(setSelectedEvidence, item.id)}/>{item.original_filename} · {new Date(item.submitted_at).toLocaleDateString()}</label>)}</fieldset>}
      </>}
      {['acoustic_test', 'pressure_test'].includes(method) && <><label>Test supporting evidence (optional for inconclusive/not performed)<input type="file" multiple accept="image/jpeg,image/png,image/webp,image/tiff,image/heic,image/heif,application/pdf,.tif,.tiff,.heic,.heif" onChange={(event) => setFiles(Array.from(event.target.files || []))}/></label><button type="button" className="water-upload-button" disabled={busy || !files.length} onClick={upload}>{busy ? 'Saving…' : 'Upload test evidence'}</button>{!!selectedEvidence.length && <small>{selectedEvidence.length} uploaded evidence item(s) will be associated with this test.</small>}</>}
      {method === 'infrastructure_records' && <label>Utility record source / asset reference<input required maxLength="300" value={source} onChange={(event) => setSource(event.target.value)} placeholder="Map layer, utility record ID, or connection reference"/></label>}
      {['acoustic_test', 'pressure_test'].includes(method) && <><div className="water-form-grid"><label>Test date/time<input required type="datetime-local" value={testDate} onChange={(event) => setTestDate(event.target.value)}/></label><label>Technician name<input required maxLength="120" value={testTechnician} onChange={(event) => setTestTechnician(event.target.value)}/></label></div><div className="water-form-grid"><label>Test result<select required value={result} onChange={(event) => setResult(event.target.value)}><option value="">Select result</option><option value="Pass">Pass</option><option value="Fail">Fail</option><option value="Inconclusive">Inconclusive</option><option value="Not Performed">Not Performed</option></select></label><label>Equipment used<input required maxLength="300" value={equipment} onChange={(event) => setEquipment(event.target.value)} placeholder="Equipment / test type"/></label></div>{method === 'acoustic_test' && <><label>Test location<input required value={testLocation} onChange={(event) => setTestLocation(event.target.value)}/></label><div className="water-form-grid"><label>Measured readings<input value={testReadings} onChange={(event) => setTestReadings(event.target.value)} placeholder="Enter observed readings"/></label><label>Units<input value={testUnits} onChange={(event) => setTestUnits(event.target.value)} placeholder="e.g. dB"/></label></div><label>Acoustic technician remarks<textarea rows="2" value={acousticRemarks} onChange={(event) => setAcousticRemarks(event.target.value)}/></label></>}{method === 'pressure_test' && <><div className="water-form-grid"><label>Duration<input required value={testDuration} onChange={(event) => setTestDuration(event.target.value)} placeholder="e.g. 30 minutes"/></label><label>Pressure unit<select value={pressureUnit} onChange={(event) => setPressureUnit(event.target.value)}><option>kPa</option><option>bar</option><option>psi</option><option>MPa</option></select></label></div><div className="water-form-grid"><label>Initial pressure<input type="number" min="0" step="any" value={initialPressure} onChange={(event) => setInitialPressure(event.target.value)}/></label><label>Final pressure<input type="number" min="0" step="any" value={finalPressure} onChange={(event) => setFinalPressure(event.target.value)}/></label></div>{initialPressure !== '' && finalPressure !== '' && <small>Calculated pressure drop: {(Number(initialPressure) - Number(finalPressure)).toFixed(2)} {pressureUnit}</small>}<label>Pressure technician remarks<textarea rows="2" value={pressureRemarks} onChange={(event) => setPressureRemarks(event.target.value)}/></label></>}</>}
      {method === 'uploaded_evidence' && !!workflow.evidence.length && <fieldset className="water-evidence-select"><legend>Select uploaded evidence reviewed</legend>{workflow.evidence.map((item) => <label key={item.id}><input type="checkbox" checked={selectedEvidence.includes(item.id)} onChange={() => toggle(setSelectedEvidence, item.id)}/>{item.original_filename} · {item.media_type}</label>)}</fieldset>}
      <label>Findings and inspector comments<textarea required minLength="3" maxLength="4000" rows="3" value={findings} onChange={(event) => setFindings(event.target.value)} placeholder="Record observations, readings, limitations, and relevant evidence."/></label>
      {['leakage_confirmed', 'leakage_not_confirmed'].includes(status) && <label>Final administrator decision explanation<textarea required minLength="3" maxLength="4000" rows="3" value={finalExplanation} onChange={(event) => setFinalExplanation(event.target.value)} placeholder="Explain the evidence and basis for this final decision."/></label>}
      {status === 'leakage_confirmed' && <fieldset className="water-evidence-select water-confirm-support"><legend>Required supporting records: field inspection and positive acoustic/pressure test</legend>{candidates.map((item) => <label key={item.id}><input type="checkbox" checked={selectedSupport.includes(item.id)} onChange={() => toggle(setSelectedSupport, item.id)}/>{label(item.status)} · {item.method?.replaceAll('_', ' ')} · {item.actor_name} · {new Date(item.created_at).toLocaleString()}</label>)}{!candidates.length && <small>Record a field inspection and positive acoustic/pressure test before confirmation.</small>}</fieldset>}
      {status === 'leakage_confirmed' && <ul className="water-confirm-checklist"><li className={hasField ? 'complete' : ''}>{hasField ? 'Complete' : 'Required'}: select a field inspection with attached photo evidence.</li><li className={hasPassingTest ? 'complete' : ''}>{hasPassingTest ? 'Complete' : 'Required'}: select a passing acoustic or pressure test.</li><li className={finalExplanation.trim().length >= 3 ? 'complete' : ''}>{finalExplanation.trim().length >= 3 ? 'Complete' : 'Required'}: provide the final administrator explanation.</li></ul>}
      <button className="water-save-button" disabled={busy || !findings.trim() || (status === 'leakage_confirmed' && !(hasField && hasPassingTest))}>{busy ? 'Saving…' : status === 'leakage_confirmed' ? 'Confirm leakage with evidence' : 'Save verification entry'}</button>
      {status === 'satellite_anomaly_detected' && <small className="water-stage-note">This stage records an observation only. It never confirms leakage.</small>}
      {status === 'awaiting_field_inspection' && method === 'field_inspection' && <small className="water-stage-note">The status remains “Awaiting Field Inspection” until you advance the workflow after recording the inspection.</small>}
      {message && <p role="status" className="water-verify-message">{message}</p>}
    </form>

    <section className="water-verify-history"><h4>Verification history</h4>{workflow.history.length ? <ol>{[...workflow.history].reverse().map((item) => <li key={item.id}><div><b>{label(item.status)}</b><span>{item.method?.replaceAll('_', ' ') || 'Workflow status'}{item.result ? ` · ${item.result}` : ''} · {item.actor_name} · {new Date(item.created_at).toLocaleString()}</span><p>{item.findings}</p>{item.inspector_name && <small>Inspector: {item.inspector_name}{item.inspection_date ? ` · ${new Date(item.inspection_date).toLocaleDateString()}` : ''}{item.inspection_gps_latitude != null ? ` · GPS ${item.inspection_gps_latitude}, ${item.inspection_gps_longitude}` : ''}</small>}{item.visible_water_accumulation != null && <small>Visible water accumulation: {item.visible_water_accumulation ? 'observed' : 'not observed'}</small>}{item.nearby_pipe_observations && <small>Infrastructure observation: {item.nearby_pipe_observations}</small>}{item.inspection_notes && <small>Inspection notes: {item.inspection_notes}</small>}{item.inspector_remarks && <small>Inspector remarks: {item.inspector_remarks}</small>}{item.acoustic_test_result && <small>Acoustic: {item.acoustic_test_result} ? {item.acoustic_technician_name || 'Technician not recorded'} ? {item.acoustic_test_date ? new Date(item.acoustic_test_date).toLocaleString() : 'date unavailable'} ? location: {item.acoustic_test_location || 'not recorded'} ? equipment: {item.acoustic_equipment_used || item.equipment_details || 'not recorded'} ? readings: {item.acoustic_measured_readings || 'not recorded'} {item.acoustic_units || ''} ? remarks: {item.acoustic_remarks || 'none'}</small>}{item.pressure_test_result && <small>Pressure: {item.pressure_test_result} ? {item.pressure_technician_name || 'Technician not recorded'} ? {item.pressure_test_date ? new Date(item.pressure_test_date).toLocaleString() : 'date unavailable'} ? duration: {item.pressure_test_duration || 'not recorded'} ? {item.initial_pressure ?? '?'} ? {item.final_pressure ?? '?'} {item.initial_pressure_unit || ''} ? drop {item.pressure_drop ?? 'not recorded'} ? remarks: {item.pressure_remarks || 'none'}</small>}{item.infrastructure_source && <small>Infrastructure source: {item.infrastructure_source} (location context only)</small>}{item.equipment_details && <small>Equipment: {item.equipment_details}</small>}{item.final_decision_explanation && <small>Administrator decision: {item.final_decision_explanation}</small>}{item.evidence_ids?.map((id) => { const evidence = workflow.evidence.find((entry) => entry.id === id); return evidence ? <SecureMediaLink className="water-history-evidence" key={id} path={evidence.file_path}>View {evidence.original_filename}</SecureMediaLink> : null })}</div></li>)}</ol> : <p className="water-verify-muted">No verification entries yet. The report remains suspected leakage.</p>}</section>
  </section>
}
