import ApartmentOutlined from "@mui/icons-material/ApartmentOutlined";
import DescriptionOutlined from "@mui/icons-material/DescriptionOutlined";
import FactCheckOutlined from "@mui/icons-material/FactCheckOutlined";
import HomeOutlined from "@mui/icons-material/HomeOutlined";
import RuleOutlined from "@mui/icons-material/RuleOutlined";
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
  { path: "/documents", label: "Documents", icon: <DescriptionOutlined fontSize="small" />, group: "Documents" },
  {
    path: "/documents/upload",
    label: "Upload Center",
    icon: <UploadFileOutlined fontSize="small" />,
    group: "Documents",
  },
  {
    path: "/administration/companies",
    label: "Companies",
    icon: <ApartmentOutlined fontSize="small" />,
    group: "Administration",
  },
  {
    path: "/administration/approval-policies",
    label: "Approval policies",
    icon: <RuleOutlined fontSize="small" />,
    group: "Administration",
  },
];
