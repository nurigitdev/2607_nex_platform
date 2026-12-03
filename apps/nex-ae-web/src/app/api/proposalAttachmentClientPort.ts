export interface ProposalAttachmentManifestItem {
  readonly attachment_id: string;
  readonly object_ref: string;
  readonly display_name: string;
  readonly media_type: string;
  readonly size_bytes: number;
  readonly content_sha256: string;
}

export interface ProposalAttachmentManifest {
  readonly attachment_batch_id: string;
  readonly items: readonly ProposalAttachmentManifestItem[];
}

export interface ProposalAttachmentClientPort {
  readonly clientMode: "mock" | "fetch";
  readonly createBatch: (input: {
    readonly conversationId: string;
    readonly interactionId: string;
  }) => Promise<{ readonly attachment_batch_id: string }>;
  readonly uploadItem: (batchId: string, input: {
    readonly attachmentId: string;
    readonly file: File;
  }) => Promise<unknown>;
  readonly finalizeBatch: (batchId: string) => Promise<unknown>;
  readonly lockBatch: (batchId: string) => Promise<ProposalAttachmentManifest>;
  readonly contentRoute: (
    batchId: string,
    attachmentId: string,
    options?: { readonly download?: boolean },
  ) => string;
}
