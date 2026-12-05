import {useEffect} from 'react';
import {useThemeStore} from './App';
export function useTheme(){const mode=useThemeStore(s=>s.mode);useEffect(()=>{const media=matchMedia('(prefers-color-scheme: dark)');const apply=()=>{const theme=mode==='system'?(media.matches?'dark':'light'):mode;document.documentElement.dataset.theme=theme;document.documentElement.style.colorScheme=theme;};apply();if(mode==='system')media.addEventListener('change',apply);return()=>media.removeEventListener('change',apply);},[mode]);}
