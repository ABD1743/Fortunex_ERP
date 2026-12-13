import ApartmentOutlined from "@mui/icons-material/ApartmentOutlined";
import AutoAwesomeOutlined from "@mui/icons-material/AutoAwesomeOutlined";
import CalendarMonthOutlined from "@mui/icons-material/CalendarMonthOutlined";
import CurrencyExchangeOutlined from "@mui/icons-material/CurrencyExchangeOutlined";
import DescriptionOutlined from "@mui/icons-material/DescriptionOutlined";
import FactCheckOutlined from "@mui/icons-material/FactCheckOutlined";
import FactoryOutlined from "@mui/icons-material/FactoryOutlined";
import HomeOutlined from "@mui/icons-material/HomeOutlined";
import InboxOutlined from "@mui/icons-material/InboxOutlined";
import Inventory2Outlined from "@mui/icons-material/Inventory2Outlined";
import LocalOfferOutlined from "@mui/icons-material/LocalOfferOutlined";
import RuleOutlined from "@mui/icons-material/RuleOutlined";
import StorefrontOutlined from "@mui/icons-material/StorefrontOutlined";
import UploadFileOutlined from "@mui/icons-material/UploadFileOutlined";
import type { ReactElement } from "react";

/**
 * Navigation entries. A module is added here when its first screen ships; nothing is listed
 * before it works.
 */
export interface NavItem {
  path: string;
  label: string;
  icon: ReactElement;
  group: string;
}

export const navItems: NavItem[] = [
  { path: "/", label: "Home", icon: <HomeOutlined fontSize="small" />, group: "Workspace" },
  { path: "/approvals", label: "Approvals", icon: <FactCheckOutlined fontSize="small" />, group: "Workspace" },
  { path: "/ai/inbox", label: "Document Inbox", icon: <InboxOutlined fontSize="small" />, group: "Documents" },
  { path: "/documents", label: "Documents", icon: <DescriptionOutlined fontSize="small" />, group: "Documents" },
  {
    path: "/documents/upload",
    label: "Upload Center",
    icon: <UploadFileOutlined fontSize="small" />,
    group: "Documents",
  },
  { path: "/masters/buyers", label: "Buyers", icon: <StorefrontOutlined fontSize="small" />, group: "Master data" },
  { path: "/masters/brands", label: "Brands", icon: <LocalOfferOutlined fontSize="small" />, group: "Master data" },
  { path: "/masters/suppliers", label: "Suppliers", icon: <Inventory2Outlined fontSize="small" />, group: "Master data" },
  { path: "/masters/factories", label: "Factories", icon: <FactoryOutlined fontSize="small" />, group: "Master data" },
  { path: "/masters/seasons", label: "Seasons", icon: <CalendarMonthOutlined fontSize="small" />, group: "Master data" },
  {
    path: "/masters/currencies",
    label: "Currencies",
    icon: <CurrencyExchangeOutlined fontSize="small" />,
    group: "Master data",
  },
  {
    path: "/administration/companies",
    label: "Companies and banks",
    icon: <ApartmentOutlined fontSize="small" />,
    group: "Administration",
  },
  {
    path: "/administration/approval-policies",
    label: "Approval policies",
    icon: <RuleOutlined fontSize="small" />,
    group: "Administration",
  },
  {
    path: "/ai/settings",
    label: "AI automation",
    icon: <AutoAwesomeOutlined fontSize="small" />,
    group: "Administration",
  },
];
