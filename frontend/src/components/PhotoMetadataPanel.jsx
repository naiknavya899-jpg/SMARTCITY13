import { useEffect, useMemo, useState } from 'react'
import MapView from './MapView'
import { SecureMedia, SecureMediaLink } from './SecureMedia'
import { api } from '../services/api'

const usable = (latitude, longitude) => Number.isFinite(Number(latitude)) && Number.isFinite(Number(longitude))
  && Number(latitude) >= -90 && Number(latitude) <= 90 && Number(longitude) >= -180 && Number(longitude) <= 180

function valueText(value) {
  if (value === null || value === undefined || value === '') return 'Unavailable'
  if (typeof value === 'object') return JSON.stringify(value)
  return String(value)
}

function statusText(metadata, manualLocation) {
  if (manualLocation) return 'Manual Location Provided'
  const gps = metadata?.gps || {}
  if (metadata?.exif_available && usable(gps.latitude, gps.longitude)) return 'GPS Available'
  if (!metadata?.exif_available && metadata?.status !== 'extraction_error') return 'EXIF Not Available'
  if (metadata?.status === 'extraction_error') return 'Metadata extraction error'
  if (metadata?.status === 'metadata_partially_available') return 'Metadata Partially Available · GPS Not Available'
  return 'GPS Not Available'
}

export default function PhotoMetadataPanel({
  complaintId, evidenceId, filePath, filename, metadata, metadataStatus, metadataError,
  fileSizeBytes, mimeType, sha256, sha256Current, integrityStatus,
  uploadedAt, extractedAt, manualLatitude, manualLongitude, reportLocation, deviceLocation,
}) {
  const gps = metadata?.gps || {}
  const camera = metadata?.camera || {}
  const image = metadata?.image || {}
  const hasExifGps = usable(gps.latitude, gps.longitude)
  const hasManual = usable(manualLatitude, manualLongitude)
  const storedManual = hasManual ? [Number(manualLatitude), Number(manualLongitude)] : null
  const exifPoint = hasExifGps ? [Number(gps.latitude), Number(gps.longitude)] : null
  const [draftLocation, setDraftLocation] = useState(null)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [savedLocation, setSavedLocation] = useState(storedManual)
  const photoStatus = statusText(metadata, savedLocation)
  const fallbackCenter = usable(reportLocation?.[0], reportLocation?.[1]) ? reportLocation.map(Number) : [0, 0]
  const fallbackDevice = usable(deviceLocation?.[0], deviceLocation?.[1]) ? deviceLocation.map(Number) : null
  const mapCenter = draftLocation || exifPoint || fallbackDevice || savedLocation || fallbackCenter
  const markers = [
    ...(exifPoint ? [{ id: 'exif-photo-location', lat: exifPoint[0], lng: exifPoint[1], statusColor: '#16A34A', popup: 'EXIF camera GPS · supporting metadata, unverified' }] : []),
    ...(fallbackDevice ? [{ id: 'device-location', lat: fallbackDevice[0], lng: fallbackDevice[1], statusColor: '#2563EB', popup: 'Device location at report submission · not the photo capture location' }] : []),
    ...(savedLocation ? [{ id: 'manual-photo-location', lat: savedLocation[0], lng: savedLocation[1], statusColor: '#7C3AED', popup: 'Manually supplied image location · unverified' }] : []),
    ...(draftLocation ? [{ id: 'draft-photo-location', lat: draftLocation[0], lng: draftLocation[1], statusColor: '#F59E0B', popup: 'Unsaved manually selected image location' }] : []),
  ]
  const displayGps = hasExifGps ? `${gps.latitude}, ${gps.longitude}` : 'Unavailable'
  const summary = useMemo(() => ({
    GPS: gps,
    camera,
    image,
    mobile: metadata?.mobile || {},
    raw: metadata?.raw || {},
  }), [metadata, gps, camera, image])

  useEffect(() => { setSavedLocation(storedManual); setDraftLocation(null) }, [manualLatitude, manualLongitude])

  const saveManualLocation = async () => {
    if (!draftLocation) return
    setSaving(true); setError('')
    try {
      const saved = await api.setWaterLeakPhotoLocation(complaintId, {
        evidence_id: evidenceId ?? null,
        latitude: draftLocation[0], longitude: draftLocation[1],
      })
      setSavedLocation([saved.latitude, saved.longitude]); setDraftLocation(null)
    } catch (requestError) { setError(requestError.message || 'Could not save the manually selected image location.') }
    finally { setSaving(false) }
  }

  const downloadJson = () => {
    const payload = {
      complaint_id: complaintId, evidence_id: evidenceId ?? null, original_filename: filename,
      uploaded_at: uploadedAt, exif_extracted_at: extractedAt, file_size_bytes: fileSizeBytes,
      mime_type: mimeType, sha256_at_upload: sha256, sha256_current: sha256Current,
      integrity_status: integrityStatus, metadata_status: metadataStatus,
      extraction_error: metadataError, metadata, manual_location: savedLocation
        ? { latitude: savedLocation[0], longitude: savedLocation[1], source: 'manual', verified: false } : null,
      limitation: 'EXIF may be modified. A hash identifies the file since upload but does not establish whether it was edited before upload.',
    }
    const url = URL.createObjectURL(new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json' }))
    const link = document.createElement('a'); link.href = url; link.download = `${filename || 'photo'}-metadata.json`; link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  return <article className="photo-metadata-card">
    <header className="photo-metadata-header"><div><b>{filename || 'Uploaded image'}</b><span className={`photo-metadata-status ${hasExifGps ? 'is-gps' : ''}`}>{photoStatus}</span></div><button type="button" onClick={downloadJson}>Download JSON</button></header>
    <div className="photo-metadata-content">
      <div className="photo-metadata-preview">
        {filePath ? <SecureMediaLink path={filePath}><SecureMedia path={filePath} alt={`Original image: ${filename || 'uploaded evidence'}`}/></SecureMediaLink> : <span>Original file unavailable</span>}
        {filePath && <SecureMediaLink path={filePath} download className="photo-original-download">Download original image</SecureMediaLink>}
        <small>Preserved original · no image processing was performed</small>
      </div>
      <div className="photo-metadata-facts">
        <dl>
          <div><dt>GPS latitude / longitude (EXIF)</dt><dd>{displayGps}</dd></div>
          <div><dt>Altitude · direction · accuracy</dt><dd>{valueText(gps.altitude_m)} m · {valueText(gps.direction_degrees)}° · {valueText(gps.horizontal_accuracy_m)} m</dd></div>
          <div><dt>GPS timestamp · reference</dt><dd>{valueText(gps.timestamp_utc)} · {valueText(gps.coordinate_reference)}</dd></div>
          {usable(deviceLocation?.[0], deviceLocation?.[1]) && <div><dt>Device location at report submission</dt><dd>{Number(deviceLocation[0]).toFixed(6)}, {Number(deviceLocation[1]).toFixed(6)} · not the image capture GPS</dd></div>}
          <div><dt>Capture time · timezone</dt><dd>{valueText(image.datetime_original || image.datetime || image.datetime_digitized)} · {valueText(image.datetime_original_timezone || image.datetime_timezone)}</dd></div>
          <div><dt>Camera · lens</dt><dd>{[camera.manufacturer, camera.model, camera.lens_manufacturer, camera.lens_model].filter(Boolean).join(' · ') || 'Unavailable'}</dd></div>
          <div><dt>Image</dt><dd>{valueText(image.format || mimeType)} · {valueText(image.width)} × {valueText(image.height)} px · {valueText(image.color_space)}</dd></div>
          <div><dt>Exposure</dt><dd>{valueText(camera.focal_length_mm)} mm · f/{valueText(camera.aperture_f_number)} · ISO {valueText(camera.iso)} · shutter {valueText(camera.shutter_speed)} · flash {valueText(camera.flash)}</dd></div>
          <div><dt>File and extraction</dt><dd>{valueText(fileSizeBytes)} bytes · {valueText(mimeType)} · uploaded {valueText(uploadedAt)} · EXIF extracted {valueText(extractedAt)}</dd></div>
          <div><dt>SHA-256 at upload</dt><dd className="photo-metadata-hash">{sha256 || 'Unavailable'}<br/>{integrityStatus === 'matches' ? 'Stored file matches upload hash' : integrityStatus === 'changed_since_upload' ? 'Stored file changed after upload' : 'Current file hash unavailable'}</dd></div>
        </dl>
        <small>EXIF is supporting metadata, not proof of capture time or place. GPS coordinates describe the camera’s reported location, not necessarily the leak. SHA-256 checks file identity since upload only; it cannot show whether the image was edited before upload.</small>
        {metadataError && <p role="alert">Metadata extraction issue: {metadataError}</p>}
      </div>
    </div>
    <section className="photo-metadata-location"><div><h5>Image location</h5>{hasExifGps ? <p>EXIF GPS: {displayGps} · available but unverified.</p> : savedLocation ? <p>Manual location: {savedLocation[0].toFixed(6)}, {savedLocation[1].toFixed(6)} · supplied by reviewer.</p> : <p>No image GPS is available. Choose the image location on the map only if known. The map’s initial view uses the separately reported incident location and is not image GPS.</p>}</div>
      <MapView center={mapCenter} zoom={hasExifGps || fallbackDevice || savedLocation ? 16 : 13} maxZoom={19} height="280px" markers={markers} onMapClick={(lat, lon) => { setDraftLocation([lat, lon]); setError('') }}/>
      {draftLocation && <div className="photo-manual-location-actions"><span>Selected manually: {draftLocation[0].toFixed(6)}, {draftLocation[1].toFixed(6)}</span><button type="button" disabled={saving} onClick={saveManualLocation}>{saving ? 'Saving…' : 'Save manual image location'}</button></div>}
      {error && <p role="alert" className="photo-metadata-error">{error}</p>}
    </section>
    <details className="photo-metadata-raw"><summary>All extracted EXIF values</summary><pre>{JSON.stringify(summary, null, 2)}</pre></details>
  </article>
}
