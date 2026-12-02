// One icon per thing the interface shows, from Lucide (ISC licence, tree-shaken: only
// the icons used here end up in the bundle). Kept in one place so that the screens
// stay consistent: the same source has the same icon everywhere.
import {
  Activity,
  ArrowDown,
  ArrowUp,
  CalendarClock,
  Check,
  ChevronLeft,
  ChevronRight,
  CircleAlert,
  Cloud,
  CloudSun,
  Cpu,
  Droplets,
  Files,
  Gauge,
  Globe,
  HardDrive,
  KeyRound,
  Keyboard,
  Layers,
  Laptop,
  LayoutDashboard,
  Lock,
  LockOpen,
  MapPin,
  MemoryStick,
  Monitor,
  Palette,
  Network,
  Newspaper,
  Pencil,
  Plus,
  RefreshCw,
  Save,
  Settings,
  Thermometer,
  Trash2,
  Wind,
  Wifi,
  WifiOff,
} from "lucide-react";

// The icon of each source of a metric.
export const SOURCE_ICONS = {
  cpu: Cpu,
  gpu: Monitor,
  ram: MemoryStick,
  disk: HardDrive,
  network: Network,
  disk_io: HardDrive,
};

// The icon of each kind of display.
export const KIND_ICONS = {
  metric: Gauge,
  feed: Newspaper,
  weather: CloudSun,
  forecast: CalendarClock,
};

// The icon of each shape a metric can take.
export const STYLE_ICONS = {
  percent: Thermometer,
  bar: Activity,
  graph: Activity,
  disk: HardDrive,
  rates: Wind,
};

// The icons of the navigation, the actions and the status.
export const UI = {
  dashboard: LayoutDashboard,
  edit: Pencil,
  usb: Monitor,
  computer: Laptop,
  settings: Settings,
  look: Palette,
  add: Plus,
  remove: Trash2,
  save: Save,
  token: KeyRound,
  place: MapPin,
  web: Globe,
  down: ArrowDown,
  up: ArrowUp,
  // The dashboard's lock and its page carousel.
  lock: Lock,
  unlock: LockOpen,
  previous: ChevronLeft,
  next: ChevronRight,
  online: Wifi,
  offline: WifiOff,
  refresh: RefreshCw,
  ok: Check,
  problem: CircleAlert,
  weather: Cloud,
  humidity: Droplets,
  wind: Wind,
  empty: Layers,
  // The two sub-menus of the USB screen view.
  pages: Files,
  keyboard: Keyboard,
};
