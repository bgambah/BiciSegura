import L from 'leaflet'
import 'leaflet/dist/leaflet.css'
import theft from '../assets/markers/theft.svg'
import accident from '../assets/markers/accident.svg'
import pothole from '../assets/markers/pothole.svg'
import roadwork from '../assets/markers/roadwork.svg'
import flooding from '../assets/markers/flooding.svg'
import other from '../assets/markers/other.svg'
import fallback from '../assets/markers/default.svg'

export const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000/api'

const ICONS = { theft, pothole, accident, roadwork, flooding, other }


export const TYPES = [
  { v: 'theft', l: 'Robo' }, { v: 'pothole', l: 'Bache' }, { v: 'accident', l: 'Accidente' },
  { v: 'roadwork', l: 'Obra' }, { v: 'flooding', l: 'Inundación' }, { v: 'harassment', l: 'Acoso' },
  { v: 'obstruction', l: 'Obstrucción' }, { v: 'other', l: 'Otro' }
].map((t) => ({ ...t, icon: ICONS[t.v] || fallback }))
export const SEVERITY = { low: 'Baja', medium: 'Media', high: 'Alta' }

export const iconFor = (t) =>
  L.icon({ iconUrl: ICONS[t] || fallback, iconSize: [32, 42], iconAnchor: [16, 42], popupAnchor: [0, -38] })

export function createMap(el, { fitRoute = false } = {}) {
  const map = L.map(el, { zoomControl: false, preferCanvas: true, fadeAnimation: !fitRoute })
  if (!fitRoute) map.setView([4.6097, -74.0817], 12)
  
  L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    referrerPolicy: 'strict-origin',
    maxZoom: 19, attribution: '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> · <a href="/privacidad.html#fuentes" target="_blank" rel="noopener">Fuentes</a>'
  }).addTo(map)
  
  const observer = new ResizeObserver(() => {
    // KeepAlive desconecta el contenedor temporalmente al abrir Reportar.
    if (el.isConnected && el.clientWidth && el.clientHeight) map.invalidateSize()
  })
  observer.observe(el)
  map.once('unload', () => observer.disconnect())
  return map
}

export const dot = (map, ll, color, r = 9) =>
  L.circleMarker(ll, { radius: r, color: '#fff', weight: 2, fillColor: color, fillOpacity: 1 }).addTo(map)

export { L }
