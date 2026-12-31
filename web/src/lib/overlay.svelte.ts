/** Menus and dialogs that can be opened from anywhere. */

import type { IconName } from './icons';

export interface MenuItem {
  label: string;
  icon: IconName;
  run: () => void;
  danger?: boolean;
}

class Overlay {
  menu = $state<{ items: MenuItem[]; x: number; y: number } | null>(null);
  /** A link that is being decided on, with its inbox entry if it has one. */
  share = $state<{ url: string; inbox?: number; ask?: boolean } | null>(null);
  /** Several links of the inbox that are decided on together. */
  many = $state<number[] | null>(null);
  password = $state<((confirmed: boolean) => void) | null>(null);

  openMenu(button: HTMLElement, items: MenuItem[]): void {
    const box = button.getBoundingClientRect();
    const height = items.length * 44 + 14;
    const below = box.bottom + height < innerHeight - 8;
    this.menu = {
      items,
      x: Math.max(8, Math.min(box.right - 240, innerWidth - 256)),
      y: below ? box.bottom + 2 : Math.max(8, box.top - height),
    };
  }

  confirmPassword(): Promise<boolean> {
    return new Promise((resolve) => {
      this.password = (confirmed) => {
        this.password = null;
        resolve(confirmed);
      };
    });
  }
}

export const overlay = new Overlay();
