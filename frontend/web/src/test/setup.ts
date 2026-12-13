import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";

// Slower PCs and CI runners need more than the default second for a debounce plus a re-render.
configure({ asyncUtilTimeout: 5_000 });
