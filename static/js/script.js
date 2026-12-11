
const participantes = [];

let sorteioAtual = null;
let chaveAdminAtual = null;

const menuComecar = document.getElementById("menu_comecar");
const cadastro = document.getElementById("cadastro");
const processamento = document.getElementById("processamento");
const conclusao = document.getElementById("conclusao");

const btnComecar = document.getElementById("btn-comecar");
const formParticipante = document.getElementById("form-participante");
const listaParticipantes = document.getElementById("lista-participantes");
const btnSortear = document.getElementById("btn-sortear");
const btnNovoSorteio = document.getElementById("btn-novo-sorteio");

const inputNome = document.getElementById("nome-participante");
const inputEmail = document.getElementById("email-participante");

// Inicia o cadastro
btnComecar.addEventListener("click", () => {
    menuComecar.hidden = true;
    cadastro.hidden = false;
});

// Adiciona participante
formParticipante.addEventListener("submit", (event) => {
    event.preventDefault();

    const nome = inputNome.value.trim();
    const email = inputEmail.value.trim();

    if (!nome || !email) {
        alert("Preencha o nome e o e-mail.");
        return;
    }

    const emailExiste = participantes.some(
        participante => participante.email.toLowerCase() === email.toLowerCase()
    );

    if (emailExiste) {
        alert("Esse e-mail já foi cadastrado.");
        return;
    }

    participantes.push({ nome, email });

    atualizarLista();

    inputNome.value = "";
    inputEmail.value = "";
    inputNome.focus();
});

// Atualiza a lista visual
function atualizarLista() {
    listaParticipantes.innerHTML = "";

    participantes.forEach((participante, index) => {
        const item = document.createElement("li");

        const texto = document.createElement("span");
        texto.textContent = `${participante.nome} — ${participante.email}`;

        const botaoRemover = document.createElement("button");
        botaoRemover.type = "button";
        botaoRemover.textContent = "Remover";

        botaoRemover.addEventListener("click", () => {
            participantes.splice(index, 1);
            atualizarLista();
        });

        item.appendChild(texto);
        item.appendChild(botaoRemover);
        listaParticipantes.appendChild(item);
    });

    btnSortear.disabled = participantes.length < 3;
}

// Realiza o sorteio
btnSortear.addEventListener("click", async () => {
    if (participantes.length < 3) {
        alert("Cadastre pelo menos 3 participantes.");
        return;
    }

    const confirmacao = confirm(
        `Confirmar o sorteio com ${participantes.length} participantes?\n\nOs e-mails serão enviados e o resultado ficará salvo.`
    );

    if (!confirmacao) return;

    cadastro.hidden = true;
    processamento.hidden = false;

    btnSortear.disabled = true;

    try {
        const resposta = await fetch("/api/sorteios", {
            method: "POST",
            headers: {
                "Content-Type": "application/json"
            },
            body: JSON.stringify({
                participantes: participantes
            })
        });

        const dados = await resposta.json();

        if (!resposta.ok && resposta.status !== 207) {
            throw new Error(dados.erro || "Não foi possível realizar o sorteio.");
        }

        sorteioAtual = dados.sorteio_id;
        chaveAdminAtual = dados.chave_admin;

        // Guarda a chave administrativa apenas nesta sessão do navegador.
        sessionStorage.setItem(
            `amigo_oculto_${sorteioAtual}`,
            chaveAdminAtual
        );

        processamento.hidden = true;
        conclusao.hidden = false;

        mostrarResultadoEnvios(dados);

    } catch (erro) {
        processamento.hidden = true;
        cadastro.hidden = false;

        btnSortear.disabled = false;

        alert(erro.message || "Erro ao realizar o sorteio.");
    }
});

// Exibe o resultado do envio dos e-mails
function mostrarResultadoEnvios(dados) {
    const mensagem = document.getElementById("mensagem-conclusao");

    if (!mensagem) {
        alert(
            dados.sucesso
                ? "Sorteio realizado e e-mails aceitos pelo servidor de envio!"
                : "O sorteio foi salvo, mas alguns e-mails precisam ser reenviados."
        );
        return;
    }

    if (dados.sucesso) {
        mensagem.textContent =
            "Sorteio realizado! O servidor de e-mail aceitou todas as mensagens.";
    } else {
        mensagem.textContent =
            "O sorteio foi salvo, mas alguns e-mails não foram enviados. Você poderá tentar novamente.";
    }

    // Mostra a chave de administração para permitir reenvios.
    const areaChave = document.getElementById("chave-administrativa");

    if (areaChave) {
        areaChave.textContent = chaveAdminAtual;
    }
}

// Reenvia somente os e-mails pendentes
async function reenviarPendentes() {
    if (!sorteioAtual || !chaveAdminAtual) {
        alert("Não foi possível recuperar os dados administrativos deste sorteio.");
        return;
    }

    try {
        const resposta = await fetch(
            `/api/sorteios/${sorteioAtual}/reenvio`,
            {
                method: "POST",
                headers: {
                    "X-Admin-Key": chaveAdminAtual
                }
            }
        );

        const dados = await resposta.json();

        if (!resposta.ok && resposta.status !== 207) {
            throw new Error(dados.erro || "Falha ao reenviar os e-mails.");
        }

        mostrarResultadoEnvios(dados);

        if (dados.sucesso) {
            alert("Todos os envios pendentes foram aceitos pelo servidor.");
        } else {
            alert("Ainda existem envios pendentes. Tente novamente mais tarde.");
        }

    } catch (erro) {
        alert(erro.message);
    }
}

// Botão opcional de reenvio, caso exista no HTML
const btnReenviar = document.getElementById("btn-reenviar");

if (btnReenviar) {
    btnReenviar.addEventListener("click", reenviarPendentes);
}

// Começa outro cadastro sem apagar sorteios anteriores
btnNovoSorteio.addEventListener("click", () => {
    participantes.length = 0;

    sorteioAtual = null;
    chaveAdminAtual = null;

    atualizarLista();

    conclusao.hidden = true;
    menuComecar.hidden = false;

    const mensagem = document.getElementById("mensagem-conclusao");

    if (mensagem) {
        mensagem.textContent = "";
    }
});
