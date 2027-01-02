import {
  ArrowRight, BadgeCheck, Banknote, Bell, BookOpen, Briefcase, CalendarDays, ChartPie, Circle, Contact, Crown, Eye,
  FileDown, FileText, GraduationCap, HandCoins, History, IdCard, Inbox, KeyRound, Landmark, LayoutDashboard, LifeBuoy,
  ListChecks, Megaphone, Menu, MessageSquare, Receipt, ScrollText, Search, ShieldCheck, SlidersHorizontal, Tag, Ticket,
  UserCog, UserPlus, Users, Wallet, Plus, ArrowLeft, Trash2, Upload, Settings, Moon, Sun, type LucideIcon,
} from 'lucide-react';

/** Names the server uses in the menu. */
const ICONS: Record<string, LucideIcon> = {
  'arrow-right': ArrowRight, 'badge-check': BadgeCheck, banknote: Banknote, bell: Bell, 'book-open': BookOpen,
  briefcase: Briefcase, 'calendar-days': CalendarDays, 'chart-pie': ChartPie, contact: Contact, crown: Crown, eye: Eye,
  'file-down': FileDown, 'file-text': FileText, 'graduation-cap': GraduationCap, 'hand-coins': HandCoins,
  history: History, 'id-card': IdCard, inbox: Inbox, 'key-round': KeyRound, landmark: Landmark,
  'layout-dashboard': LayoutDashboard, 'life-buoy': LifeBuoy, 'list-checks': ListChecks, megaphone: Megaphone,
  menu: Menu, 'message-square': MessageSquare, receipt: Receipt, 'scroll-text': ScrollText, search: Search,
  'shield-check': ShieldCheck, 'sliders-horizontal': SlidersHorizontal, tag: Tag, ticket: Ticket, 'user-cog': UserCog,
  plus: Plus, 'arrow-left': ArrowLeft, trash: Trash2, upload: Upload, settings: Settings, moon: Moon, sun: Sun,
  'user-plus': UserPlus, users: Users, wallet: Wallet,
};

export function Icon({ name, size = 18 }: { name: string; size?: number }) {
  const Glyph = ICONS[name] ?? Circle;
  return <Glyph size={size} strokeWidth={1.9} aria-hidden="true" style={{ flex: 'none' }} />;
}
