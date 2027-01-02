export type Role = 'superuser' | 'dean' | 'guild' | 'association_admin';

export interface NavItem { label: string; icon: string; url: string; badge: number }
export interface NavGroup { label: string; items: NavItem[]; more: NavItem[] }

export interface Session {
  user: { id: number; name: string; first_name: string };
  role: Role | null;
  role_label: string;
  association: { name: string; logo: string | null } | null;
  theme: Record<string, string>;
  navigation: NavGroup[];
  links: Record<string, string>;
  can_add: Record<'Announcement' | 'Event' | 'Expense' | 'Membership' | 'Payment', boolean>;
  classic_admin: string | null;
}

export interface Money { billed: number; owed: number; collected: number; spent: number; in_hand: number; rate: number | null }
export interface AssociationRow { id: number; name: string; members: number; billed: number; owed: number; rate: number | null }
export interface EventRow {
  id: number; title: string; date: string; venue: string; association: string; registered: number; url: string;
  /** The uploaded picture, if the event has one. */
  poster?: string | null;
}
export interface OpenCharge {
  id: number; member: string; registration_number: string; association: string; title: string;
  due_date: string | null; left: number;
}

export interface SuperuserData {
  active_memberships: number;
  joined_this_month: number;
  waiting: { count: number; title: string; detail: string; url: string }[];
  associations: AssociationRow[];
  largest: (AssociationRow & { trend: number[]; collected: number })[];
  money: Money;
  activity: { id: number; who: string; what: string; amount: string | null; where: string; at: string }[];
}
export interface DeanData {
  /** Null when a superuser has switched off money totals for the role. */
  money: Money | null;
  associations: AssociationRow[];
  members: number;
  faculties: { name: string; members: number }[];
  without_faculty: number;
  events: EventRow[];
}
export interface GuildData {
  events: EventRow[];
  draft_count: number;
  announcement_count: number;
  announcements: { id: number; title: string; audience: string; published: boolean; at: string; url: string }[];
  cabinet: { name: string; year: string } | null;
  executives: { id: number; name: string; position: string; photo: string | null }[];
  members: number;
  associations: number;
}
export interface AssociationAdminData {
  /** Null when a superuser has switched off money totals for the role. */
  money: Money | null;
  members: number;
  billed_members: { paid: number; part: number; unpaid: number };
  open_charges: OpenCharge[];
  open_charge_count: number;
  overdue_count: number;
  months: { month: string; in: number; out: number }[];
  payments: { id: number; member: string; amount: number; method: string; at: string }[];
  events: EventRow[];
}
export type Dashboard =
  | { role: 'superuser'; data: SuperuserData }
  | { role: 'dean'; data: DeanData }
  | { role: 'guild'; data: GuildData }
  | { role: 'association_admin'; data: AssociationAdminData }
  | { role: null; data: null };

export interface SearchGroup {
  label: string; icon: string; items: { text: string; url: string }[]; has_more: boolean; list_url: string;
}
export type FieldErrors = Record<string, string[]>;

/* Sections: every list and record page */
export type CellType = 'empty' | 'text' | 'status' | 'bool' | 'date' | 'datetime' | 'money' | 'number' | 'image' | 'file';
export interface CellValue { type: CellType; value: string | number | boolean | null }
export interface SectionInfo { name: string; title: string; one: string; can_add: boolean }
export interface Action {
  name: string; label: string; confirm: string; page: 'attach' | null; danger: boolean; reason: string;
  record_only?: boolean;
}
export interface Notice { kind: 'success' | 'warning' | 'error'; text: string }
export interface SectionList {
  section: SectionInfo;
  columns: { name: string; label: string; sort: number | null }[];
  rows: { id: number; name: string; cells: CellValue[] }[];
  count: number; total: number; page: number; pages: number; searchable: boolean; filtered: boolean;
  filters: { title: string; choices: { label: string; query: string; selected: boolean }[] }[];
  ordering: Record<string, 'asc' | 'desc'>;
  actions: Action[];
}
export interface Choice { value: string; label: string }
export interface Field {
  name: string; label: string; help?: string; required?: boolean; disabled?: boolean;
  kind: 'text' | 'textarea' | 'email' | 'password' | 'password_hash' | 'number' | 'bool' | 'choice' | 'many' | 'date'
    | 'datetime' | 'image' | 'file' | 'hidden' | 'readonly';
  value?: string | boolean | string[];
  choices?: Choice[]; remote?: boolean; source?: string; related?: string | null; clearable?: boolean; max?: number | null;
  /** The field that decides which choices are offered here. */
  depends_on?: string;
  cell?: CellValue;
}
export interface InlineRow { id: number | null; name: string; fields: Field[]; hidden: { name: string; value: string }[] }
export interface Inline {
  prefix: string; title: string; one: string; section: string; initial: number; max: number | null;
  can_add: boolean; can_delete: boolean; elsewhere?: boolean; rows: InlineRow[];
  template: { fields: Field[]; hidden: { name: string; value: string }[] } | null;
}
export interface RecordPage {
  section: SectionInfo; id: number | null; name: string; picture: string | null;
  groups: { title: string; description: string; fields: Field[] }[];
  inlines: Inline[]; can_save: boolean; can_delete: boolean; tools: Action[];
  facts: { label: string; value: string }[]; password_url: string | null;
}

/* Reports, imports, calendar and settings */
export interface Attention { items: { count: number; text: string; icon: string; url: string }[] }
export interface BillingReport {
  association: { id: number; name: string } | null;
  associations: { id: number; name: string }[];
  bills: { id: number; title: string; association: string; members: number; due: number; collected: number; waived: number; left: number }[];
  totals: { members: number; due: number; collected: number; waived: number; left: number };
  owing: { id: number; member: string; bill: string; left: number }[];
  owing_count: number; can_open: boolean;
}
export interface ImportModule {
  key: string; label: string; importable: boolean; updateable: boolean;
  export: { csv: string; xlsx: string }; template: { csv: string; xlsx: string };
}
export interface ImportCheck {
  module: string; label: string; columns: string[]; hidden: number;
  counts: { total: number; valid: number; invalid: number; duplicates: number; creates: number; updates: number };
  rows: { row: number; status: 'CREATE' | 'UPDATE' | 'DUPLICATE' | 'INVALID'; error: string; values: string[] }[];
}
export type Ability = 'view' | 'add' | 'change' | 'delete';
export interface Permissions {
  roles: { key: string; label: string; people: number; off: number; sections: { key: string; label: string; switches: Partial<Record<Ability, boolean>> }[] }[];
  changes: { id: number; who: string; kind: 'on' | 'off' | 'reset'; role: string; what: string; action: Ability | null; at: string }[];
}
