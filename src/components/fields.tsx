import { FC } from "react";
import { TextField } from "@decky/ui";

/**
 * Typed wrapper around @decky/ui's Steam-native TextField. Using the real
 * Steam TextField (rather than a raw <input>) is what makes the Deck's
 * on-screen keyboard pop up automatically when the field is focused.
 *
 * The wrapper deliberately takes a small, explicit prop surface and passes
 * everything through as `any` to sidestep the (incorrect) type declarations
 * on @decky/ui's shimmed TextField.
 */
export interface DTextFieldProps {
  className?: string;
  placeholder?: string;
  value: string;
  focusOnMount?: boolean;
  onChange: (value: string) => void;
  onEnter?: () => void;
}

export const DTextField: FC<DTextFieldProps> = ({
  className,
  placeholder,
  value,
  focusOnMount,
  onChange,
  onEnter,
}) => {
  const props: Record<string, unknown> = {
    className,
    placeholder,
    value,
    focusOnMount,
    onChange: (e: { target?: { value?: string } }) => onChange(e?.target?.value ?? ""),
  };
  if (onEnter) {
    props.onKeyDown = (e: { key?: string }) => {
      if (e?.key === "Enter") onEnter();
    };
  }
  return <TextField {...(props as object)} />;
};
