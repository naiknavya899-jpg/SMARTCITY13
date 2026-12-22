import { forwardRef, useEffect, useState } from 'react'

function mediaPath(path) {
  if (!path) return ''
  return String(path).replace(/^\/?uploads\//, '')
}

export function useSecureMediaUrl(path) {
  const [state, setState] = useState({ url: '', error: '' })
  useEffect(() => {
    const storedPath = mediaPath(path)
    if (!storedPath) { setState({ url: '', error: '' }); return undefined }
    const controller = new AbortController()
    let objectUrl = ''
    setState({ url: '', error: '' })
    const token = localStorage.getItem('token')
    fetch(`/api/media/file?path=${encodeURIComponent(storedPath)}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
      signal: controller.signal,
    }).then(async (response) => {
      if (!response.ok) throw new Error(response.status === 401 ? 'Sign in to view this file.' : 'This file is unavailable or you do not have access.')
      objectUrl = URL.createObjectURL(await response.blob())
      setState({ url: objectUrl, error: '' })
    }).catch((error) => {
      if (error.name !== 'AbortError') setState({ url: '', error: error.message || 'This file is unavailable.' })
    })
    return () => { controller.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl) }
  }, [path])
  return state
}

export const SecureMedia = forwardRef(function SecureMedia({ path, as = 'img', alt = '', ...props }, ref) {
  const { url, error } = useSecureMediaUrl(path)
  if (!url) return error ? <span role="status" className={props.className}>{error}</span> : <span role="status" className={props.className}>Loading file…</span>
  if (as === 'video') return <video ref={ref} src={url} aria-label={alt} {...props} />
  return <img ref={ref} src={url} alt={alt} {...props} />
})

export function SecureMediaLink({ path, download = false, children, className, onClick, ...props }) {
  const handleClick = async (event) => {
    event.preventDefault()
    onClick?.(event)
    const openedWindow = download ? null : window.open('about:blank', '_blank')
    if (openedWindow) openedWindow.opener = null
    const token = localStorage.getItem('token')
    const normalizedPath = mediaPath(path)
    try {
      const response = await fetch(`/api/media/file?path=${encodeURIComponent(normalizedPath)}&download=${download}`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      })
      if (!response.ok) throw new Error(response.status === 401 ? 'Sign in to view this file.' : 'This file is unavailable or you do not have access.')
      const url = URL.createObjectURL(await response.blob())
      if (download) {
        const link = document.createElement('a'); link.href = url; link.download = normalizedPath.split('/').pop() || 'evidence'; link.click()
      } else {
        if (openedWindow) openedWindow.location = url
        else window.location.assign(url)
      }
      window.setTimeout(() => URL.revokeObjectURL(url), 60_000)
    } catch (error) {
      if (openedWindow) openedWindow.close()
      window.dispatchEvent(new CustomEvent('app-toast', { detail: { type: 'error', message: error.message } }))
    }
  }
  return <a href="#secure-media" className={className} onClick={handleClick} {...props}>{children}</a>
}
