"use client";

import { FileImage, FileSpreadsheet, LoaderCircle, Paperclip, X } from "lucide-react";
import { useId, useRef, useState, type ChangeEvent } from "react";

import type { TaskAttachment } from "@/lib/types";

const MAX_FILE_COUNT = 5;
const MAX_FILE_SIZE = 10 * 1024 * 1024;
const MAX_TOTAL_SIZE = 25 * 1024 * 1024;

const ACCEPTED_FILE_TYPES = [
  "image/png",
  "image/jpeg",
  "image/webp",
  "text/csv",
  "application/csv",
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
];

const ACCEPTED_EXTENSIONS = new Set(["png", "jpg", "jpeg", "webp", "csv", "xlsx"]);

function extensionFor(filename: string): string {
  return filename.split(".").pop()?.toLowerCase() ?? "";
}

function isAcceptedFile(file: File): boolean {
  return ACCEPTED_FILE_TYPES.includes(file.type) || ACCEPTED_EXTENSIONS.has(extensionFor(file.name));
}

function isImageFile(file: File): boolean {
  return file.type.startsWith("image/") || ["png", "jpg", "jpeg", "webp"].includes(extensionFor(file.name));
}

function fileKey(file: File): string {
  return `${file.name}:${file.size}:${file.lastModified}`;
}

function formatFileSize(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function TaskAttachmentPicker({
  files,
  onFilesChange,
  disabled = false,
  uploading = false,
}: {
  files: File[];
  onFilesChange: (files: File[]) => void;
  disabled?: boolean;
  uploading?: boolean;
}) {
  const inputId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const [validationError, setValidationError] = useState<string | null>(null);

  const addFiles = (event: ChangeEvent<HTMLInputElement>) => {
    const selected = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    if (selected.length === 0) {
      return;
    }

    const next = [...files];
    const keys = new Set(next.map(fileKey));
    let totalSize = next.reduce((total, file) => total + file.size, 0);
    const errors: string[] = [];

    for (const file of selected) {
      const key = fileKey(file);
      if (keys.has(key)) {
        errors.push(`${file.name} is already attached.`);
        continue;
      }
      if (!isAcceptedFile(file)) {
        errors.push(`${file.name} is not supported. Use PNG, JPEG, WebP, CSV, or XLSX.`);
        continue;
      }
      if (file.size > MAX_FILE_SIZE) {
        errors.push(`${file.name} is larger than 10 MB.`);
        continue;
      }
      if (next.length >= MAX_FILE_COUNT) {
        errors.push("You can attach up to 5 files.");
        break;
      }
      if (totalSize + file.size > MAX_TOTAL_SIZE) {
        errors.push("Attachments can total up to 25 MB.");
        break;
      }
      next.push(file);
      keys.add(key);
      totalSize += file.size;
    }

    setValidationError(errors[0] ?? null);
    onFilesChange(next);
  };

  const removeFile = (key: string) => {
    onFilesChange(files.filter((file) => fileKey(file) !== key));
    setValidationError(null);
    window.requestAnimationFrame(() => triggerRef.current?.focus());
  };

  const unavailable = disabled || uploading;

  return (
    <div className="task-attachment-picker">
      <input
        ref={inputRef}
        id={inputId}
        className="visually-hidden"
        data-testid="task-attachments-input"
        type="file"
        multiple
        accept=".png,.jpg,.jpeg,.webp,.csv,.xlsx,image/png,image/jpeg,image/webp,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        aria-label="Choose files to attach"
        onChange={addFiles}
        disabled={unavailable}
        tabIndex={-1}
      />
      <div className="task-attachment-toolbar">
        <button
          ref={triggerRef}
          type="button"
          className="px-btn ghost task-attachment-trigger"
          onClick={() => inputRef.current?.click()}
          disabled={unavailable || files.length >= MAX_FILE_COUNT}
          aria-controls={files.length > 0 ? "task-attachment-list" : undefined}
          aria-describedby="task-attachment-help"
          aria-busy={uploading}
        >
          {uploading ? (
            <LoaderCircle size={16} aria-hidden="true" className="task-attachment-spinner" />
          ) : (
            <Paperclip size={16} aria-hidden="true" />
          )}
          {uploading ? "Uploading files…" : "Attach files"}
        </button>
        <span className="meta" id="task-attachment-help">
          PNG, JPEG, WebP, CSV, or XLSX · 10 MB each
        </span>
      </div>

      {files.length > 0 && (
        <ul className="task-attachment-list" id="task-attachment-list" aria-label="Attached files">
          {files.map((file) => {
            const key = fileKey(file);
            const Icon = isImageFile(file) ? FileImage : FileSpreadsheet;
            return (
              <li className="task-attachment" key={key} data-testid="task-attachment">
                <Icon className="task-attachment-icon" size={18} aria-hidden="true" />
                <span className="task-attachment-details">
                  <span className="task-attachment-name" title={file.name}>
                    {file.name}
                  </span>
                  <span className="task-attachment-size">{formatFileSize(file.size)}</span>
                </span>
                <button
                  type="button"
                  className="task-attachment-remove"
                  onClick={() => removeFile(key)}
                  disabled={unavailable}
                  aria-label={`Remove ${file.name}`}
                >
                  <X size={16} aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {validationError && (
        <p className="task-attachment-error" role="alert">
          {validationError}
        </p>
      )}
      <p className="sr-only" aria-live="polite" aria-atomic="true">
        {uploading
          ? `Uploading ${files.length} ${files.length === 1 ? "file" : "files"}.`
          : files.length > 0
            ? `${files.length} ${files.length === 1 ? "file" : "files"} attached.`
            : "No files attached."}
      </p>
    </div>
  );
}

export function TaskAttachmentSummary({ attachments }: { attachments: TaskAttachment[] }) {
  if (attachments.length === 0) {
    return null;
  }

  return (
    <ul className="task-source-attachment-list" aria-label="Source files">
      {attachments.map((attachment) => {
        const Icon = attachment.attachment_type === "image" ? FileImage : FileSpreadsheet;
        return (
          <li className="task-source-attachment" key={attachment.id}>
            <Icon className="task-attachment-icon" size={16} aria-hidden="true" />
            <span className="task-attachment-details">
              <span className="task-attachment-name" title={attachment.filename}>
                {attachment.filename}
              </span>
              <span className="task-attachment-size">
                {formatFileSize(attachment.size_bytes)}
              </span>
            </span>
          </li>
        );
      })}
    </ul>
  );
}
