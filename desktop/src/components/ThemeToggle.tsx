import { Monitor, Moon, Sun } from "lucide-react";

import { useTheme, type Theme } from "../lib/theme";
import { Segmented } from "./ui";

/**
 * Light, system, dark.
 *
 * Three states rather than a two-way switch, because "follow the machine" is a
 * real preference and a toggle cannot express it: a user on a machine that goes
 * dark at sunset has no way to say so.
 *
 * System sits in the middle so the control reads as a dimmer.
 */
export function ThemeToggle() {
  const { theme, setTheme } = useTheme();

  const options: { value: Theme; label: React.ReactNode; title: string }[] = [
    { value: "light", label: <Sun className="h-3 w-3" strokeWidth={2} />, title: "Light" },
    {
      value: "system",
      label: <Monitor className="h-3 w-3" strokeWidth={2} />,
      title: "Follow the system",
    },
    { value: "dark", label: <Moon className="h-3 w-3" strokeWidth={2} />, title: "Dark" },
  ];

  return <Segmented label="Theme" value={theme} options={options} onChange={setTheme} />;
}
