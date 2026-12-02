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
  Clock,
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
  List,
  Info,
  LayoutGrid,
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
  Timer,
  Trash2,
  Volume2,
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

// The icon of each kind of widget of the USB screen, keyed by the widget type. A type that is
// not here falls back to the generic widgets icon in the editor.
export const WIDGET_ICONS = {
  clock: Clock,
  weather: CloudSun,
  forecast: CalendarClock,
  cpu: Cpu,
  gpu: Monitor,
  ram: MemoryStick,
  disk: HardDrive,
  network: Network,
  audio: Volume2,
  graph: Activity,
  processes: List,
  timer: Timer,
  rss: Newspaper,
};

// The icons of the navigation, the actions and the status.
export const UI = {
  dashboard: LayoutDashboard,
  edit: Pencil,
  usb: Monitor,
  computer: Laptop,
  widgets: LayoutGrid,
  info: Info,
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
