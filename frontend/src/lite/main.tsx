import '@fontsource/ibm-plex-mono/latin-400.css'
import '@fontsource/ibm-plex-mono/latin-600.css'
import '@fontsource/ibm-plex-sans-condensed/latin-400.css'
import '@fontsource/ibm-plex-sans-condensed/latin-600.css'
import { createRoot } from 'react-dom/client'
import '../styles.css'
import { App } from './App'
import './lite.css'

createRoot(document.getElementById('root')!).render(<App />)
