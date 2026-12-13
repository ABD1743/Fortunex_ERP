import { Box, type SxProps, type Theme } from "@mui/material";

import { tokens } from "./theme";

/** The tree of the Fortunex logo, measured from the original artwork. `public/favicon.svg` is the same. */
function Mark() {
  return (
    <>
      <circle cx="329" cy="329" r="304.5" fill="none" stroke={tokens.yellow} strokeWidth="49" />
      <path
        fill={tokens.yellow}
        d="M329 183 488 341V409L330 251 305 276V206Z M257 255V324L171 409V341Z M257 389V458L171 543V474Z M305 620V340L330 316 488 474V542L354 410V620Z"
      />
    </>
  );
}

const LETTERS =
  "M0 2H79V23H26V55H66V75H26V129H0Z" +
  "M117 65A65 65 0 0 1 247 65A65 65 0 0 1 117 65ZM144 65A38.5 42 0 0 0 221 65A38.5 42 0 0 0 144 65Z" +
  "M293 2H350C373 2 386 18 386 41C386 59 375 72 358 78L387 129H358L330 80H318V129H293ZM318 23V60H343C354 60 360 52 360 41C360 30 354 23 343 23Z" +
  "M429 2H522V23H488V129H462V23H429Z" +
  "M567 2H593V82C593 98 603 107 618 107C633 107 643 98 643 82V2H669V82C669 112 649 131 618 131C587 131 567 112 567 82Z" +
  "M720 2H746L803 88V2H829V129H803L746 43V129H720Z" +
  "M880 2H954V23H906V54H949V75H906V108H954V129H880Z" +
  "M1000 2H1030L1054 43 1079 2H1108L1069 65 1109 129H1079L1053 87 1027 129H998L1038 65Z";

interface Props {
  /** "mark": the tree only; "row": tree and name side by side; "stacked": the full logo. */
  variant?: "mark" | "row" | "stacked";
  height: number;
  /** Colour of the name: charcoal on light surfaces, white on the app bar. */
  ink?: string;
  sx?: SxProps<Theme>;
}

export function Logo({ variant = "mark", height, ink = tokens.charcoal, sx }: Props) {
  const box = { mark: "0 0 658 658", row: "0 0 2190 658", stacked: "0 0 1109 910" }[variant];
  return (
    <Box component="svg" role="img" aria-label="Fortunex" viewBox={box} sx={{ height, display: "block", flexShrink: 0, ...sx }}>
      {variant === "stacked" ? (
        <g transform="translate(221 0)">
          <Mark />
        </g>
      ) : (
        <Mark />
      )}
      {variant === "row" && <path fill={ink} fillRule="evenodd" transform="translate(850 244) scale(1.2)" d={LETTERS} />}
      {variant === "stacked" && <path fill={ink} fillRule="evenodd" transform="translate(0 778)" d={LETTERS} />}
    </Box>
  );
}
