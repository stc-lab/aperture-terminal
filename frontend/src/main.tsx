import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/latin-600.css'
import '@fontsource/ibm-plex-sans-condensed/latin-400.css'
import '@fontsource/ibm-plex-sans-condensed/latin-600.css'
import { createRoot } from 'react-dom/client'
import { App } from './App'
import { BROWSER } from './backend'
import { openLight } from './engine/device'
import './styles.css'

if (!BROWSER || !openLight()) createRoot(document.getElementById('root')!).render(<App />)
