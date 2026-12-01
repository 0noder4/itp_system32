import Image from "next/image";
import { cn } from "@/lib/utils";

interface ItpLogoProps {
  className?: string;
  width?: number;
  height?: number;
  priority?: boolean;
}

/**
 * Renders the horizontal ITP logotype in black for light mode and white for dark mode
 * using CSS theme classes so there is no white pill wrapper or hydration flicker.
 */
export function ItpLogo({
  className = "h-auto w-auto max-h-10 object-contain",
  width = 200,
  height = 60,
  priority = true,
}: ItpLogoProps) {
  return (
    <>
      <Image
        src="/images/ITP_LOGO_horizontal_black.png"
        alt="ITP Logo"
        width={width}
        height={height}
        className={cn(className, "dark:hidden")}
        priority={priority}
      />
      <Image
        src="/images/ITP_LOGO_horizontal_white.png"
        alt="ITP Logo"
        width={width}
        height={height}
        className={cn(className, "hidden dark:block")}
        priority={priority}
      />
    </>
  );
}
