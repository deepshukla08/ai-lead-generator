"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Loader2, Plus, Upload } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { api, uploadForm } from "@/lib/api";

interface Added {
  created: number;
  errors: string[];
}

export function AddProspects({ companyId }: { companyId: string }) {
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);

  const add = useMutation({
    mutationFn: async () => {
      if (file) {
        const form = new FormData();
        form.append("file", file);
        return uploadForm<Added>(`/companies/${companyId}/prospects/csv`, form);
      }
      const urls = text
        .split(/[\s,]+/)
        .map((u) => u.trim())
        .filter(Boolean);
      return api<Added>(`/companies/${companyId}/prospects`, {
        method: "POST",
        body: JSON.stringify({ urls }),
      });
    },
    onSuccess: async (result) => {
      await queryClient.invalidateQueries({ queryKey: ["leads"] });
      await queryClient.invalidateQueries({ queryKey: ["overview"] });
      toast.success(`${result.created} prospect${result.created === 1 ? "" : "s"} added`, {
        description: result.errors.length ? result.errors.join("; ") : "Research has started.",
      });
      setOpen(false);
      setText("");
      setFile(null);
    },
    onError: (error: Error) => toast.error(error.message),
  });

  return (
    <>
      <Button size="sm" onClick={() => setOpen(true)} className="gap-1.5">
        <Plus className="size-4" /> Add prospects
      </Button>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent className="sm:max-w-lg">
          <DialogHeader>
            <DialogTitle>Add prospects</DialogTitle>
            <DialogDescription>
              Paste company websites, one per line, or upload a CSV with a website column. Each one
              is researched, scored and, if it fits, drafted for your approval.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <Label htmlFor="prospect-urls">Websites</Label>
              <Textarea
                id="prospect-urls"
                rows={5}
                value={text}
                disabled={!!file}
                onChange={(e) => setText(e.target.value)}
                placeholder={"https://example-clinic.com\nanother-company.com"}
              />
            </div>
            <label className="hover:bg-accent/40 flex cursor-pointer items-center gap-3 rounded-lg border border-dashed p-3 text-sm transition-colors">
              <Upload className="text-muted-foreground size-4" />
              <span className="flex-1 truncate">{file ? file.name : "…or choose a CSV file"}</span>
              <input
                type="file"
                accept=".csv,text/csv"
                className="hidden"
                onChange={(e) => setFile(e.target.files?.[0] ?? null)}
              />
            </label>
          </div>
          <DialogFooter>
            <Button variant="outline" onClick={() => setOpen(false)} disabled={add.isPending}>
              Cancel
            </Button>
            <Button
              onClick={() => add.mutate()}
              disabled={add.isPending || (!text.trim() && !file)}
            >
              {add.isPending && <Loader2 className="size-4 animate-spin" />}
              Research them
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </>
  );
}
