import { useEffect, useState } from 'react';
import { Alert, Input, Modal } from 'antd';

interface ReasonModalProps {
  open: boolean;
  title: string;
  description?: string;
  placeholder?: string;
  /** true（默认）：原因必填，未填写时提交按钮禁用，并在弹窗内提示 */
  required?: boolean;
  confirmText?: string;
  danger?: boolean;
  loading?: boolean;
  errorText?: string | null;
  onCancel: () => void;
  onSubmit: (reason: string) => void;
}

/**
 * 原因填写弹窗：
 * - 「标记不合适」required=true：无原因不可提交（按钮禁用 + 后端同样 400 REASON_REQUIRED 兜底）
 * - 「转人工跟进」「取消预约」required=false：原因可选
 */
export default function ReasonModal({
  open,
  title,
  description,
  placeholder,
  required = true,
  confirmText = '提交',
  danger = false,
  loading = false,
  errorText,
  onCancel,
  onSubmit,
}: ReasonModalProps) {
  const [reason, setReason] = useState('');

  useEffect(() => {
    if (open) setReason('');
  }, [open]);

  const trimmed = reason.trim();
  const disabled = required && trimmed.length === 0;

  return (
    <Modal
      open={open}
      title={title}
      onCancel={onCancel}
      onOk={() => {
        if (disabled) return;
        onSubmit(trimmed);
      }}
      okText={confirmText}
      cancelText="取消"
      confirmLoading={loading}
      okButtonProps={{ disabled, danger }}
      destroyOnClose
      maskClosable={false}
      afterClose={() => setReason('')}
    >
      {description && <p className="modal-desc">{description}</p>}
      {errorText && (
        <Alert type="error" showIcon message={errorText} style={{ marginBottom: 12 }} />
      )}
      <Input.TextArea
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        placeholder={placeholder}
        rows={4}
        maxLength={200}
        showCount
        autoComplete="off"
        autoFocus
        status={errorText ? 'error' : undefined}
      />
      {required && trimmed.length === 0 && (
        <div className="modal-hint">必填：未填写原因时无法提交。</div>
      )}
    </Modal>
  );
}
