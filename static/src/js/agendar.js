const BASE_URL = window.location.origin;
const selectBarbeiro = document.getElementById('select-barbeiro');
const inputData = document.getElementById('data-agendamento');

// Variável que guarda a regra do barbeiro atualmente selecionado
let diasTrabalhoBarbeiro = [];
let calendario;

// Garantimos que tudo arranca apenas quando o HTML estiver pronto
document.addEventListener('DOMContentLoaded', async function() {
    
    // 1. INICIALIZA O FLATPICKR COM SEGURANÇA
    calendario = flatpickr(inputData, {
        minDate: "today",           // Bloqueia dias passados
        locale: "pt",               // Deixa os meses e dias em português
        dateFormat: "Y-m-d",        // O formato secreto que o Python/Banco recebe (ex: 2026-10-01)
        altInput: true,             // Habilita o "campo alternativo" visual para o utilizador
        altFormat: "d/m/Y",       // O formato bonito que aparece na tela para o brasileiro (ex: 01/10/2026)
        disableMobile: true,
        disable: [],                
    });

    // 2. CARREGA A LISTA DE BARBEIROS
    try {
        const resposta = await fetch(BASE_URL + '/api/barbeiros');
        const dados = await resposta.json();

        if (dados.sucesso) {
            dados.barbeiros.forEach(function(barbeiro) {
                const opcao = document.createElement('option');
                opcao.value = barbeiro.id;
                opcao.textContent = barbeiro.nome;
                selectBarbeiro.appendChild(opcao);
            });
        }
    } catch (erro) {
        console.error("Erro ao carregar barbeiros:", erro);
    }
});

// 3. Quando o cliente escolhe um barbeiro, busca a agenda dele
selectBarbeiro.addEventListener('change', async function() {
    const barbeiroId = this.value;
    
    // Limpa a data escolhida e os horários
    calendario.clear(); 
    document.getElementById('hora-agendamento').innerHTML = '<option value="" disabled selected>Escolha uma data primeiro...</option>';
    document.getElementById('hora-agendamento').disabled = true;

    try {
        const resposta = await fetch(`${BASE_URL}/api/barbeiros/${barbeiroId}/disponibilidade`);
        const dados = await resposta.json();

        if (dados.sucesso) {
            diasTrabalhoBarbeiro = dados.disponibilidade.map(item => Number(item.dia_semana));
            const datasBloqueadas = dados.datas_bloqueadas || [];

            // ==========================================
            // A MAGIA ACONTECE AQUI: Bloqueando os dias no calendário!
            // ==========================================
            calendario.set("disable", [
                ...datasBloqueadas,
                function(dataDoCalendario) {
                    const dia = dataDoCalendario.getDay();
                    // Se o dia do calendário NÃO estiver na lista de trabalho, return true (DESATIVA)
                    return !diasTrabalhoBarbeiro.includes(dia);
                }
            ]);
        }
    } catch (erro) {
        console.error("Erro ao obter horários do barbeiro:", erro);
    }
});

// ==========================================
// 4. BUSCA DE HORÁRIOS LIVRES
// ==========================================
const selectHora = document.getElementById('hora-agendamento');

inputData.addEventListener('change', async function() {
    
    // A NOSSA PROTEÇÃO: Se a data estiver vazia (quando mudamos de barbeiro), o código para aqui!
    if (!this.value) {
        return; 
    }

    // Verifica se o barbeiro foi escolhido
    if (!selectBarbeiro.value) {
        alert("Por favor, selecione um profissional primeiro.");
        calendario.clear(); // Limpa o calendário
        return;
    }

    const dataSelecionadaStr = this.value; // Formato: YYYY-MM-DD
    
    // (A validação manual antiga do dia da semana foi apagada daqui. O Flatpickr já faz esse trabalho!)

    // ==========================================
    // BUSCAR AS HORAS LIVRES NO PYTHON
    // ==========================================
    
    // Mostramos ao cliente que o sistema está a pensar
    selectHora.innerHTML = '<option value="" disabled selected>Carregando horários...</option>';
    selectHora.disabled = true;

    try {
        const barbeiroId = selectBarbeiro.value;
        
        // Fazemos o pedido, enviando a data no final do link
        const resposta = await fetch(`${BASE_URL}/api/barbeiros/${barbeiroId}/horarios?data=${dataSelecionadaStr}`);
        const dados = await resposta.json();

        if (dados.sucesso) {
            // Limpa o select para colocar as novas opções
            selectHora.innerHTML = '<option value="" disabled selected>Escolha o horário...</option>';

            if (dados.horarios.length === 0) {
                selectHora.innerHTML = '<option value="" disabled selected>Nenhum horário livre neste dia</option>';
            } else {
                // Para cada horário livre que veio do Python, criamos uma opção!
                dados.horarios.forEach(function(hora) {
                    const opcao = document.createElement('option');
                    opcao.value = hora;
                    opcao.textContent = hora;
                    selectHora.appendChild(opcao);
                });
                
                // Desbloqueia o select para o cliente clicar!
                selectHora.disabled = false; 
            }
        } else {
            alert("Erro ao carregar horários: " + dados.mensagem);
        }
    } catch (erro) {
        console.error("Erro ao buscar horários:", erro);
        selectHora.innerHTML = '<option value="" disabled selected>Erro ao carregar</option>';
    }
});

// ==========================================
// 5. ENVIAR O AGENDAMENTO PARA O BANCO DE DADOS
// ==========================================
const formAgendar = document.getElementById('form-agendar');

if (formAgendar) {
    formAgendar.addEventListener('submit', async function(evento) {
        evento.preventDefault(); // Impede a página de recarregar imediatamente

        // 1. Recolhemos os dados dos campos
        const nome = document.getElementById('nome-cliente').value;
        const data = document.getElementById('data-agendamento').value;
        const hora = document.getElementById('hora-agendamento').value;
        const barbeiroId = document.getElementById('select-barbeiro').value;
        
        // TRUQUE DO TELEFONE: Removemos a máscara (parênteses e espaços) para o banco de dados
        const telefoneComMascara = document.getElementById('telefone-cliente').value;
        const telefoneLimpo = telefoneComMascara.replace(/\D/g, ''); // Mantém apenas os números

        const btnAgendar = document.getElementById('btn-agendar');
        btnAgendar.textContent = 'A agendar...';
        btnAgendar.disabled = true;

        try {
            // 2. Enviamos os dados para a nossa nova rota no Python
            const resposta = await fetch(BASE_URL + '/api/agendar', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    nome: nome,
                    telefone: telefoneLimpo,
                    barbeiro_id: barbeiroId,
                    data: data,
                    hora: hora
                })
            });

            const dadosResposta = await resposta.json();

           if (dadosResposta.sucesso == true) {
                const nomeBarbeiro = selectBarbeiro.options[selectBarbeiro.selectedIndex].text;
                const dataFormatada = data.split('-').reverse().join('/');

                // Preenche o resume na tela de sucesso
                document.getElementById('resumo-sucesso').innerHTML = `
                    <strong>Barbeiro:</strong> ${nomeBarbeiro}<br>
                    <strong>Data:</strong> ${dataFormatada}<br> às ${hora}
                `;

                // Monta o link do whatsapp com o número do barbeiro vindo do banco
                const telBarbeiroLimpo = String(dadosResposta.telefone_barbeiro || '').replace(/\D/g, '');
                const btnWhatsapp = document.getElementById('btn-whatsapp-comprovante');

                if (telBarbeiroLimpo) {
                    const numeroWhatsapp = telBarbeiroLimpo.startsWith('55') ? telBarbeiroLimpo : `55${telBarbeiroLimpo}`;
                    const texto = `Olá! Agendei meu horário com você pelo app CorteFácil para o dia *${dataFormatada}* às *${hora}*.`;
                    btnWhatsapp.href = `https://wa.me/${numeroWhatsapp}?text=${encodeURIComponent(texto)}`;
                    btnWhatsapp.style.display = 'inline-block';
                } else {
                    btnWhatsapp.style.display = 'none';
                }

                // Esconde o formulário e exibe a tela de confirmação
                document.getElementById('titulo-pagina').style.display = 'none';
                document.getElementById('subtitulo-pagina').style.display = 'none';
                document.getElementById('aviso-agendamento-existente').style.display = 'none';
                formAgendar.style.display = 'none';
                document.getElementById('rodape-consulta').style.display = 'none';
                document.getElementById('tela-sucesso').style.display = 'block';
           } else {
                alert('❌ ' + dadosResposta.mensagem);
                btnAgendar.textContent = 'Confirmar Agendamento';
                btnAgendar.disabled = false;
           }
        } catch (erro) {
            console.error("Erro ao agendar:", erro);
            alert("Erro de conexão com o servidor. Tente novamente.");
            btnAgendar.textContent = 'Confirmar Agendamento';
            btnAgendar.disabled = false;
        }
    });
}

// ==========================================
// 5. FUNÇÃO REUTILIZÁVEL DE CONSULTA NO BANCO
// ==========================================
async function buscarAgendamentosPorTelefone(telefoneLimpo) {
    const resposta = await fetch(`${BASE_URL}/api/agendamentos/consultar?telefone=${telefoneLimpo}`);
    return await resposta.json();
}

function renderizarListaAgendamentos(agendamentos, containerDestino) {
    if (!agendamentos || agendamentos.length === 0) {
        containerDestino.innerHTML = `
            <p style="text-align: center; opacity: 0.85; padding: 10px;">
                Nenhum horário futuro encontrado para este telefone.
            </p>
        `;
        return;
    }

    containerDestino.innerHTML = agendamentos.map(item => `
        <div class="card-agendamento-item" style="border: 1px solid rgba(255,255,255,0.2); border-radius: 10px; padding: 12px 15px; margin-bottom: 10px; text-align: left;">
            <div style="font-weight: 600; font-size: 1rem;">📅 ${item.data} às ${item.hora}</div>
            <div style="font-size: 0.9rem; opacity: 0.85; margin-top: 4px;">✂️ Profissional: ${item.barbeiro}</div>
            <button type="button" 
                    class="btn-cancelar-horario" 
                    data-id="${item.id}" 
                    data-resumo="${item.data} às ${item.hora}"
                    style="margin-top: 10px; width: 100%; background-color: #dc3545; color: #fff; border: none; border-radius: 8px; padding: 8px 12px; font-size: 0.88rem; font-weight: 600; cursor: pointer;">
                Cancelar horário
            </button>
        </div>
    `).join('');
}

document.getElementById('resultado-consulta').addEventListener('click', async function(evento) {
    const botaoCancelar = evento.target.closest('.btn-cancelar-horario');
    if (!botaoCancelar) return;

    const agendamentoId = botaoCancelar.dataset.id;
    const resumoHorario = botaoCancelar.dataset.resumo;
    const telefoneLimpo = document.getElementById('telefone-consulta').value.replace(/\D/g, '');

    // Confirmação para evitar cancelamento acidental no toque
    const confirmou = confirm(`Tem certeza que deseja cancelar o horário do dia ${resumoHorario}?`);
    if (!confirmou) return;

    botaoCancelar.textContent = 'Cancelando...';
    botaoCancelar.disabled = true;

    try {
        const resposta = await fetch(`${BASE_URL}/api/agendamentos/cancelar`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                id: agendamentoId,
                telefone: telefoneLimpo
            })
        });

        const dados = await resposta.json();

        if (dados.sucesso) {
            // Remove o cartão cancelado da tela
            const card = botaoCancelar.closest('.card-agendamento-item');
            if (card) card.remove();

            // Reseta o cache da verificação automática do formulário
            ultimoTelefoneVerificado = '';

            // Se não sobrou nenhum cartão na tela, exibe a mensagem de lista vazia
            const container = document.getElementById('resultado-consulta');
            if (container.querySelectorAll('.card-agendamento-item').length === 0) {
                renderizarListaAgendamentos([], container);
            }

            alert('✅ ' + dados.mensagem);
        } else {
            alert('❌ ' + dados.mensagem);
            botaoCancelar.textContent = 'Cancelar horário';
            botaoCancelar.disabled = false;
        }
    } catch (erro) {
        console.error("Erro ao cancelar agendamento:", erro);
        alert("Erro de conexão ao tentar cancelar. Tente novamente.");
        botaoCancelar.textContent = 'Cancelar horário';
        botaoCancelar.disabled = false;
    }
});

// ==========================================
// 6. GATILHO AUTOMÁTICO NO CAMPO DE TELEFONE
// ==========================================
const inputTelefoneCliente = document.getElementById('telefone-cliente');
const boxAvisoExistente = document.getElementById('aviso-agendamento-existente');
let ultimoTelefoneVerificado = '';
let agendamentosEncontradosCache = [];

async function verificarHorarioAoDigitar(forcarVerificacao = false) {
    const telLimpo = inputTelefoneCliente.value.replace(/\D/g, '');

    // Dispara automaticamente ao completar 11 dígitos (DDD + 9 dígitos) ou ao sair do campo com 10+
    const prontoParaBuscar = telLimpo.length === 11 || (forcarVerificacao && telLimpo.length >= 10);
    if (!prontoParaBuscar || telLimpo === ultimoTelefoneVerificado) {
        return;
    }

    ultimoTelefoneVerificado = telLimpo;

    try {
        const dados = await buscarAgendamentosPorTelefone(telLimpo);
        if (dados.sucesso && dados.agendamentos.length > 0) {
            agendamentosEncontradosCache = dados.agendamentos;
            const proximo = dados.agendamentos[0]; // Já vem ordenado pelo mais próximo no SQL

            document.getElementById('texto-aviso-existente').innerHTML = `
                Você já tem um horário marcado para o dia <strong>${proximo.data}</strong> às <strong>${proximo.hora}</strong> com <strong>${proximo.barbeiro}</strong>. Deseja manter esse horário ou agendar um novo?
            `;
            boxAvisoExistente.style.display = 'block';
        } else {
            boxAvisoExistente.style.display = 'none';
        }
    } catch (erro) {
        console.error("Erro na verificação automática de telefone:", erro);
    }
}

inputTelefoneCliente.addEventListener('input', () => verificarHorarioAoDigitar(false));
inputTelefoneCliente.addEventListener('blur', () => verificarHorarioAoDigitar(true));

// Botão 1 do aviso: "Manter meu horário atual" -> leva direto para o resumo dos horários dele
document.getElementById('btn-manter-horario').addEventListener('click', function() {
    abrirTelaConsulta(inputTelefoneCliente.value, agendamentosEncontradosCache);
});

// Botão 2 do aviso: "Agendar um novo horário mesmo assim" -> fecha o aviso e libera o formulário
document.getElementById('btn-continuar-novo').addEventListener('click', function() {
    boxAvisoExistente.style.display = 'none';
});

// ==========================================
// 7. SEÇÃO DE CONSULTA MANUAL DE HORÁRIOS
// ==========================================
const secaoConsulta = document.getElementById('secao-consulta');
const inputTelefoneConsulta = document.getElementById('telefone-consulta');
const resultadoConsulta = document.getElementById('resultado-consulta');

// Aplica máscara de telefone também no campo da consulta
inputTelefoneConsulta.addEventListener('input', function() {
    let v = this.value.replace(/\D/g, '').slice(0, 11);
    if (v.length > 6) {
        this.value = `(${v.slice(0, 2)}) ${v.slice(2, 7)}-${v.slice(7)}`;
    } else if (v.length > 2) {
        this.value = `(${v.slice(0, 2)}) ${v.slice(2)}`;
    } else if (v.length > 0) {
        this.value = `(${v}`;
    }
});

function abrirTelaConsulta(telefoneInicial = '', listaPreCarregada = null) {
    document.getElementById('titulo-pagina').textContent = 'Meus Agendamentos';
    document.getElementById('subtitulo-pagina').textContent = 'Digite seu telefone para ver os horários marcados.';
    boxAvisoExistente.style.display = 'none';
    formAgendar.style.display = 'none';
    document.getElementById('rodape-consulta').style.display = 'none';
    secaoConsulta.style.display = 'block';

    if (telefoneInicial) {
        inputTelefoneConsulta.value = telefoneInicial;
    }
    if (listaPreCarregada) {
        renderizarListaAgendamentos(listaPreCarregada, resultadoConsulta);
    }
}

document.getElementById('btn-abrir-consulta').addEventListener('click', function() {
    abrirTelaConsulta();
});

document.getElementById('btn-voltar-agendar').addEventListener('click', function() {
    document.getElementById('titulo-pagina').textContent = 'Agendar Horário';
    document.getElementById('subtitulo-pagina').textContent = 'Preencha os seus dados para agendar o horário.';
    secaoConsulta.style.display = 'none';
    resultadoConsulta.innerHTML = '';
    formAgendar.style.display = 'block';
    document.getElementById('rodape-consulta').style.display = 'block';
});

document.getElementById('btn-buscar-horarios').addEventListener('click', async function() {
    const telLimpo = inputTelefoneConsulta.value.replace(/\D/g, '');
    if (telLimpo.length < 10) {
        alert("Digite um número de telefone válido com DDD.");
        return;
    }

    const btnBuscar = this;
    btnBuscar.textContent = 'Buscando...';
    btnBuscar.disabled = true;

    try {
        const dados = await buscarAgendamentosPorTelefone(telLimpo);
        if (dados.sucesso) {
            renderizarListaAgendamentos(dados.agendamentos, resultadoConsulta);
        } else {
            alert(dados.mensagem || "Erro ao consultar horários.");
        }
    } catch (erro) {
        console.error("Erro na consulta manual:", erro);
        alert("Erro de conexão ao consultar horários.");
    } finally {
        btnBuscar.textContent = 'Buscar meus horários';
        btnBuscar.disabled = false;
    }
});