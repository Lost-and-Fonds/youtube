# YouTube plugin instructions

This repository owns the YouTube Input protocol, discovery, filtering, and
yt-dlp acquisition. It must not depend on Stashd core or contain provider
logic elsewhere. Use PHP 8.5, PER-CS3, strict PSR-4, and code-as-paragraphs
vertical spacing. Run `composer lint`, `composer test`, and `composer test:static`.

## Native Input development

Read [the behavioural reconciliation](native/RECONCILIATION.md) before adding or changing native provider capabilities. The PHP Input is the maintained behavioural reference; reuse or port existing provider behaviour rather than independently reinventing it. Record deliberate departures and update the inventory when implementation or evidence changes. Retain the v0.20 contract, custody, identity and recovery semantics; do not copy the legacy runtime interfaces. Core and SDK capability gaps belong in their owning repositories. The reconciliation's staged priorities are not a requirement to deliver full PHP parity in the first live trial.
