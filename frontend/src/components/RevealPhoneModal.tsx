import { useEffect, useState } from 'react';
import { Alert, Button, Input, Modal, message } from 'antd';
import { EyeOutlined } from '@ant-design/icons';
import { ApiError, api, errorMessage } from '../api/client';

interface RevealPhoneModalProps {
  open: boolean;
  candidateId: string;
  phoneToken: string;
  phoneMasked: string;
  onClose: () => void;
}

interface DetokenizeResult {
  value: string;
  type: string;
}

/**
 * 查看完整手机号：
 * 1) 必须填写查看原因（为空时「确认查看」禁用）；
 * 2) 调用 POST /api/v1/vault/detokenize {token, reason}（写入审计）；
 * 3) 完整号码只保存在本组件的临时 state，仅显示一次；关闭/切换候选人即清空，不写任何浏览器缓存。
 */
export default function RevealPhoneModal({
  open,
  candidateId,
  phoneToken,
  phoneMasked,
  onClose,
}: RevealPhoneModalProps) {
  const [reason, setReason] = useState('');
  const [phone, setPhone] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // 关闭弹窗：立即丢弃明文
  useEffect(() => {
    if (!open) {
      setPhone(null);
      setReason('');
      setError(null);
    }
  }, [open]);

  // 切换候选人：丢弃上一位候选人的明文与原因
  useEffect(() => {
    setPhone(null);
    setReason('');
    setError(null);
  }, [candidateId]);

  const trimmed = reason.trim();

  const handleReveal = async () => {
    if (!trimmed) return;
    setLoading(true);
    setError(null);
    try {
      const res = await api<DetokenizeResult>('/vault/detokenize', {
        method: 'POST',
        body: { token: phoneToken, reason: trimmed },
      });
      setPhone(res.value);
    } catch (e) {
      const text =
        e instanceof ApiError && e.code === 'REASON_REQUIRED'
          ? '请填写查看原因'
          : errorMessage(e, '查看失败，请稍后重试');
      setError(text);
      message.error(text);
    } finally {
      setLoading(false);
    }
  };

  const handleClose = () => {
    setPhone(null);
    setReason('');
    setError(null);
    onClose();
  };

  return (
    <Modal
      open={open}
      title="查看完整手机号"
      onCancel={handleClose}
      maskClosable={false}
      destroyOnClose
      footer={
        phone === null
          ? [
              <Button key="cancel" onClick={handleClose}>
                取消
              </Button>,
              <Button
                key="reveal"
                type="primary"
                icon={<EyeOutlined />}
                disabled={trimmed.length === 0}
                loading={loading}
                onClick={handleReveal}
              >
                确认查看
              </Button>,
            ]
          : [
              <Button key="close" type="primary" onClick={handleClose}>
                关闭
              </Button>,
            ]
      }
    >
      {phone === null ? (
        <>
          <Alert
            type="info"
            showIcon
            message={`即将查看：${phoneMasked}`}
            description="查看完整手机号需填写原因，并写入审计日志（vault detokenize）。完整号码仅显示一次，不写入任何缓存。"
            style={{ marginBottom: 16 }}
          />
          {error && (
            <Alert type="error" showIcon message={error} style={{ marginBottom: 12 }} />
          )}
          <div className="modal-field-label">查看原因（必填）</div>
          <Input.TextArea
            value={reason}
            onChange={(e) => setReason(e.target.value)}
            rows={3}
            maxLength={200}
            showCount
            placeholder="如：需电话确认面试时间"
            autoComplete="off"
            status={error ? 'error' : undefined}
          />
          {trimmed.length === 0 && (
            <div className="modal-hint">未填写查看原因时无法提交。</div>
          )}
        </>
      ) : (
        <>
          <Alert
            type="warning"
            showIcon
            message="仅显示一次，关闭后不再显示"
            description="明文仅保存在当前弹窗内存中，不写入浏览器缓存或本地存储；再次查看需重新填写原因并再次调用 vault detokenize。"
            style={{ marginBottom: 16 }}
          />
          <div className="revealed-phone-box">
            <div className="revealed-phone-label">完整手机号（合成数据）</div>
            <div className="revealed-phone-value" data-testid="revealed-phone">
              {phone}
            </div>
          </div>
        </>
      )}
    </Modal>
  );
}
