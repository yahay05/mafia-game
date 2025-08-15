// Toast notification system
class ToastManager {
    constructor() {
        this.container = null;
        this.toasts = new Map();
        this.toastId = 0;
        this.init();
    }

    init() {
        // Create toast container
        this.container = document.createElement('div');
        this.container.id = 'toast-container';
        this.container.className = 'fixed bottom-4 right-4 z-50 flex flex-col gap-2 max-w-sm w-full pointer-events-none';
        document.body.appendChild(this.container);
    }

    show(message, type = 'info', options = {}) {
        const {
            duration = 5000,
            title = null,
            action = null,
            persistent = false
        } = options;

        const toastId = ++this.toastId;
        
        // Create toast element
        const toast = document.createElement('div');
        toast.id = `toast-${toastId}`;
        toast.className = this.getToastClasses(type);
        
        // Create toast content
        const content = this.createToastContent(message, type, title, action, toastId);
        toast.innerHTML = content;
        
        // Add to container with animation
        this.container.appendChild(toast);
        this.toasts.set(toastId, toast);
        
        // Trigger animation
        requestAnimationFrame(() => {
            toast.classList.remove('translate-x-full', 'opacity-0');
            toast.classList.add('translate-x-0', 'opacity-100');
        });
        
        // Auto dismiss
        if (!persistent && duration > 0) {
            setTimeout(() => {
                this.dismiss(toastId);
            }, duration);
        }
        
        // Add event listeners
        this.addEventListeners(toast, toastId, action);
        
        return toastId;
    }

    getToastClasses(type) {
        const baseClasses = 'transform translate-x-full opacity-0 transition-all duration-300 ease-in-out pointer-events-auto relative p-4 rounded-lg shadow-lg border flex items-start gap-3 max-w-sm w-full';
        
        const typeClasses = {
            'success': 'bg-green-50 border-green-200 text-green-900',
            'error': 'bg-red-50 border-red-200 text-red-900',
            'warning': 'bg-yellow-50 border-yellow-200 text-yellow-900',
            'info': 'bg-blue-50 border-blue-200 text-blue-900'
        };
        
        // For dark theme (since your app uses dark theme)
        const darkTypeClasses = {
            'success': 'bg-green-900 border-green-700 text-green-100',
            'error': 'bg-red-900 border-red-700 text-red-100',
            'warning': 'bg-yellow-900 border-yellow-700 text-yellow-100',
            'info': 'bg-blue-900 border-blue-700 text-blue-100'
        };
        
        return `${baseClasses} ${darkTypeClasses[type] || darkTypeClasses.info}`;
    }

    createToastContent(message, type, title, action, toastId) {
        const icon = this.getIcon(type);
        
        let content = `
            <div class="flex-shrink-0">
                ${icon}
            </div>
            <div class="flex-1 min-w-0">
                ${title ? `<div class="text-sm font-medium">${title}</div>` : ''}
                <div class="text-sm ${title ? 'mt-1 opacity-90' : ''}">${message}</div>
                ${action ? `<div class="mt-3"><button class="toast-action text-xs font-medium px-2 py-1 rounded bg-opacity-20 bg-white hover:bg-opacity-30 transition-colors">${action.label}</button></div>` : ''}
            </div>
            <button class="toast-close flex-shrink-0 p-1 rounded hover:bg-opacity-20 hover:bg-white transition-colors" aria-label="Close">
                <svg class="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path stroke-linecap="round" stroke-linejoin="round" stroke-width="2" d="M6 18L18 6M6 6l12 12"></path>
                </svg>
            </button>
        `;
        
        return content;
    }

    getIcon(type) {
        const icons = {
            'success': `<svg class="w-5 h-5 text-green-400" fill="currentColor" viewBox="0 0 20 20">
                <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zm3.707-9.293a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"></path>
            </svg>`,
            'error': `<svg class="w-5 h-5 text-red-400" fill="currentColor" viewBox="0 0 20 20">
                <path fill-rule="evenodd" d="M10 18a8 8 0 100-16 8 8 0 000 16zM8.707 7.293a1 1 0 00-1.414 1.414L8.586 10l-1.293 1.293a1 1 0 101.414 1.414L10 11.414l1.293 1.293a1 1 0 001.414-1.414L11.414 10l1.293-1.293a1 1 0 00-1.414-1.414L10 8.586 8.707 7.293z" clip-rule="evenodd"></path>
            </svg>`,
            'warning': `<svg class="w-5 h-5 text-yellow-400" fill="currentColor" viewBox="0 0 20 20">
                <path fill-rule="evenodd" d="M8.257 3.099c.765-1.36 2.722-1.36 3.486 0l5.58 9.92c.75 1.334-.213 2.98-1.742 2.98H4.42c-1.53 0-2.493-1.646-1.743-2.98l5.58-9.92zM11 13a1 1 0 11-2 0 1 1 0 012 0zm-1-8a1 1 0 00-1 1v3a1 1 0 002 0V6a1 1 0 00-1-1z" clip-rule="evenodd"></path>
            </svg>`,
            'info': `<svg class="w-5 h-5 text-blue-400" fill="currentColor" viewBox="0 0 20 20">
                <path fill-rule="evenodd" d="M18 10a8 8 0 11-16 0 8 8 0 0116 0zm-7-4a1 1 0 11-2 0 1 1 0 012 0zM9 9a1 1 0 000 2v3a1 1 0 001 1h1a1 1 0 100-2v-3a1 1 0 00-1-1H9z" clip-rule="evenodd"></path>
            </svg>`
        };
        
        return icons[type] || icons.info;
    }

    addEventListeners(toast, toastId, action) {
        // Close button
        const closeBtn = toast.querySelector('.toast-close');
        closeBtn?.addEventListener('click', () => {
            this.dismiss(toastId);
        });
        
        // Action button
        if (action && action.onClick) {
            const actionBtn = toast.querySelector('.toast-action');
            actionBtn?.addEventListener('click', () => {
                action.onClick();
                if (action.dismissOnClick !== false) {
                    this.dismiss(toastId);
                }
            });
        }
    }

    dismiss(toastId) {
        const toast = this.toasts.get(toastId);
        if (toast) {
            toast.classList.remove('translate-x-0', 'opacity-100');
            toast.classList.add('translate-x-full', 'opacity-0');
            
            setTimeout(() => {
                if (toast.parentNode) {
                    toast.parentNode.removeChild(toast);
                }
                this.toasts.delete(toastId);
            }, 300);
        }
    }

    dismissAll() {
        this.toasts.forEach((toast, toastId) => {
            this.dismiss(toastId);
        });
    }

    // Convenience methods
    success(message, options = {}) {
        return this.show(message, 'success', options);
    }

    error(message, options = {}) {
        return this.show(message, 'error', options);
    }

    warning(message, options = {}) {
        return this.show(message, 'warning', options);
    }

    info(message, options = {}) {
        return this.show(message, 'info', options);
    }
}

// Create global toast instance
window.toast = new ToastManager();

// Override the global alert function to use toast instead
const originalAlert = window.alert;
window.alert = function(message) {
    if (typeof message === 'string' && message.trim()) {
        // Determine toast type based on message content
        let type = 'info';
        if (message.toLowerCase().includes('error') || message.toLowerCase().includes('failed') || message.toLowerCase().includes('invalid')) {
            type = 'error';
        } else if (message.toLowerCase().includes('success') || message.toLowerCase().includes('updated') || message.toLowerCase().includes('saved')) {
            type = 'success';
        } else if (message.toLowerCase().includes('warn')) {
            type = 'warning';
        }
        
        window.toast.show(message, type, { duration: 4000 });
    } else {
        // Fallback to original alert for non-string messages
        originalAlert.call(window, message);
    }
};
