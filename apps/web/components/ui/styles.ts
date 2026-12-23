/** Class helpers shared by client and server components (no "use client": server components call these). */

export type Variant = "primary" | "secondary" | "ghost" | "accent";

export function buttonClass(variant: Variant = "secondary", size: "sm" | "md" | "lg" = "md") {
  const base =
    "inline-flex shrink-0 items-center justify-center gap-2 rounded-full font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-45";
  const sizes = { sm: "h-8 px-3 text-[13px]", md: "h-10 px-4 text-sm", lg: "h-12 px-6 text-base" }[size];
  const variants: Record<Variant, string> = {
    primary: "bg-brand text-paper hover:bg-brand-20",
    secondary: "border border-line bg-paper text-ink hover:border-gray-70",
    ghost: "text-ink hover:bg-wash",
    accent: "bg-accent font-semibold text-ink hover:bg-accent-75", // on dark surfaces only
  };
  return `${base} ${sizes} ${variants[variant]}`;
}


export const inputClass =
  "w-full rounded-xl border border-line bg-paper px-3.5 py-2.5 text-[15px] placeholder:text-gray-70 focus:border-ink focus:outline-none";
