import { useRef, type ReactElement, type ReactNode } from 'react'
import { Check, ChevronDown, type LucideIcon } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from '@/components/ui/dropdown-menu'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { Dialog, DialogContent, DialogTitle, DialogDescription } from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

export function Hint({
  children,
  text,
  side = 'top',
}: {
  children: ReactElement
  text: string
  side?: 'right' | 'top' | 'bottom'
}) {
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent side={side} sideOffset={7} className="max-w-64">
        {text}
      </TooltipContent>
    </Tooltip>
  )
}

interface Options<T extends string> {
  name: string
  value: T
  icon?: LucideIcon
  choices: readonly T[]
  label?: (item: T) => string
  onChange: (item: T) => void
}
export function Choice<T extends string>({
  name,
  value,
  icon: Icon,
  choices,
  label = (item) => item,
  onChange,
}: Options<T>) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" className="control" aria-label={name + ', ' + label(value)}>
          {Icon && <Icon className="control-icon text-muted-foreground" />}
          {label(value)}
          <ChevronDown className="ml-0.5 size-3.5 text-muted-foreground" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" sideOffset={6} className="min-w-44">
        {choices.map((item) => (
          <DropdownMenuItem key={item} onSelect={() => onChange(item)}>
            {label(item)}
            {value === item && <Check className="ml-auto text-blue-400" />}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function Modal({
  title,
  description,
  onClose,
  children,
  wide = false,
}: {
  title: string
  description: string
  onClose: () => void
  children: ReactNode
  wide?: boolean
}) {
  const heading = useRef<HTMLHeadingElement>(null)
  const opener = useRef<HTMLElement | null>(null)
  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <DialogContent
        onCloseAutoFocus={(event) => {
          // These controlled dialogs have no Radix trigger. Only restore focus
          // if the user hasn't moved to another dialog or a different page.
          if (document.activeElement === document.body && opener.current?.isConnected) {
            event.preventDefault()
            opener.current.focus({ preventScroll: true })
          }
        }}
        onOpenAutoFocus={(event) => {
          if (document.activeElement instanceof HTMLElement) opener.current = document.activeElement
          // The first chart control is a tooltip. Focus the heading instead
          // so it doesn't cover the title or consume the first Escape key.
          if (wide && heading.current) {
            event.preventDefault()
            heading.current.focus()
          }
        }}
        className={cn(
          'max-h-[92dvh] overflow-y-auto rounded-xl border-border bg-card p-5 sm:p-6',
          wide && 'sm:max-w-[min(95vw,960px)]',
        )}
      >
        <div className="pr-5">
          <DialogTitle ref={heading} tabIndex={wide ? -1 : undefined} className="focus:outline-none">
            {title}
          </DialogTitle>
          <DialogDescription className="mt-2 text-[13px]">{description}</DialogDescription>
        </div>
        {children}
      </DialogContent>
    </Dialog>
  )
}
