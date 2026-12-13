import BusinessOutlined from "@mui/icons-material/BusinessOutlined";
import { Button, ListItemText, Menu, MenuItem } from "@mui/material";
import { useState } from "react";

import { useCompany } from "@/shared/hooks/companyContext";

/** Active selling entity (Dynamics "legal entity" picker). Every API call is scoped to it. */
export function CompanySwitcher() {
  const { companies, activeCompany, selectCompany } = useCompany();
  const [anchor, setAnchor] = useState<HTMLElement | null>(null);
  if (companies.length === 0) return null;

  return (
    <>
      <Button
        color="inherit"
        startIcon={<BusinessOutlined fontSize="small" />}
        onClick={(e) => setAnchor(e.currentTarget)}
        aria-label="Change company"
        disabled={companies.length < 2}
        sx={{ "&.Mui-disabled": { color: "inherit" } }} // one company: nothing to choose, still readable
      >
        {activeCompany?.code ?? "Company"}
      </Button>
      <Menu anchorEl={anchor} open={Boolean(anchor)} onClose={() => setAnchor(null)}>
        {companies.map((c) => (
          <MenuItem
            key={c.id}
            selected={c.id === activeCompany?.id}
            onClick={() => {
              setAnchor(null);
              selectCompany(c.id);
            }}
          >
            <ListItemText primary={`${c.code} — ${c.legal_name}`} secondary={`${c.country_code} · ${c.functional_currency}`} />
          </MenuItem>
        ))}
      </Menu>
    </>
  );
}
