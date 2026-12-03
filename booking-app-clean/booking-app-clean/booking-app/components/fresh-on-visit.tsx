"use client";

import { Fragment, type ReactNode } from "react";

// Pages remount normally with Cache Components disabled.
// Reset booking state when the URL query changes as well.
export default function FreshOnVisit({
    children,
    extraKey = "",
}: {
    children: ReactNode;
    extraKey?: string;
}) {
    return <Fragment key={extraKey}>{children}</Fragment>;
}
