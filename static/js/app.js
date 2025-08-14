// StudyMate JavaScript functionality

document.addEventListener('DOMContentLoaded', function() {
    // Auto-dismiss alerts after 5 seconds
    const alerts = document.querySelectorAll('.alert');
    alerts.forEach(alert => {
        setTimeout(() => {
            alert.remove();
        }, 5000);
    });

    // Voice recognition setup
    if ('webkitSpeechRecognition' in window) {
        const recognition = new webkitSpeechRecognition();
        recognition.continuous = false;
        recognition.interimResults = false;
        recognition.lang = 'en-US';

        window.startVoiceInput = function() {
            recognition.start();
            document.getElementById('question').placeholder = 'Listening...';
        };

        recognition.onresult = function(event) {
            const transcript = event.results[0][0].transcript;
            document.getElementById('question').value = transcript;
            document.getElementById('question').placeholder = 'Ask a question...';
        };

        recognition.onerror = function(event) {
            console.error('Speech recognition error:', event.error);
            document.getElementById('question').placeholder = 'Ask a question...';
        };
    }

    // Enhanced question asking
    window.askQuestion = function() {
        const question = document.getElementById('question').value;
        const pdfId = document.getElementById('pdfId').value;
        
        if (!question.trim()) {
            alert('Please enter a question');
            return;
        }

        document.getElementById('answerSection').style.display = 'block';
        document.getElementById('answerContent').innerHTML = '<div class="spinner-border" role="status"><span class="visually-hidden">Loading...</span></div>';

        fetch('/api/ask', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                question: question,
                pdf_id: pdfId
            })
        })
        .then(response => response.json())
        .then(data => {
            if (data.error) {
                document.getElementById('answerContent').innerHTML = `<div class="alert alert-danger">${data.error}</div>`;
            } else {
                document.getElementById('answerContent').innerHTML = `<div class="alert alert-success">${data.answer}</div>`;
            }
        })
        .catch(error => {
            document.getElementById('answerContent').innerHTML = `<div class="alert alert-danger">Error: ${error.message}</div>`;
        });
    };

    // Generate report
    window.generateReport = function() {
        const pdfId = document.getElementById('pdfId').value;
        
        fetch('/api/generate_report', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({
                pdf_id: pdfId
            })
        })
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                alert('Report generated successfully!');
                console.log('Report data:', data.report);
            } else {
                alert('Error generating report');
            }
        })
        .catch(error => {
            alert('Error: ' + error.message);
        });
    };
});
