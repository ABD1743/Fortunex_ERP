export type NotificationCategory = "APPROVAL" | "AI" | "SYSTEM";

export interface AppNotification {
  id: string;
  type_code: string;
  category: NotificationCategory;
  title: string;
  body: string;
  link: string;
  company_id: string | null;
  subject_type: string;
  subject_id: string | null;
  created_at: string;
  read_at: string | null;
  is_read: boolean;
}

export interface NotificationSummary {
  unread: number;
}

export interface NotificationPreference {
  type_code: string;
  category: NotificationCategory;
  type_label: string;
  description: string;
  email: boolean;
  email_mandatory: boolean;
}
