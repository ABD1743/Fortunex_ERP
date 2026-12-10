import ApartmentOutlined from "@mui/icons-material/ApartmentOutlined";
import HomeOutlined from "@mui/icons-material/HomeOutlined";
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
  {
    path: "/administration/companies",
    label: "Companies",
    icon: <ApartmentOutlined fontSize="small" />,
    group: "Administration",
  },
];
