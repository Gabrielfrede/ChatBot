# ClínicaBot no navegador

Protótipo acadêmico com atendimento por FAQ e agendamento simulado. A mesma busca por TF-IDF atende o navegador e o terminal.

## Como executar no Windows

1. Extraia o ZIP e abra a pasta que contém `web.py`.
2. Na barra de endereço do Explorador de Arquivos, digite `cmd` e pressione Enter.
3. Execute os comandos abaixo. A instalação é necessária se o scikit-learn ainda não estiver instalado.

   ```cmd
   py -m pip install -r requirements.txt
   py web.py
   ```

4. Deixe o CMD aberto e acesse http://127.0.0.1:8000 no navegador. Para desligar, volte ao CMD e pressione Ctrl+C.

Para usar o modo de terminal, desligue o servidor e execute `py main.py`. Use uma modalidade por vez quando ambas apontarem para o mesmo arquivo de agenda.

## Demonstração

- Digite **Qual endereço da clínica?** para testar uma reformulação.
- Digite **Quero marcar dermatologia**, escolha um horário e clique em **Confirmar reserva**.
- Digite **Quais horários têm para dermatologia?** para conferir a lista atualizada.

O ZIP inclui uma agenda fictícia inicial. Para reaproveitar os dados da sua instalação anterior, copie seu `faq.json` e seu `agenda.json` para a pasta extraída. As reservas são gravadas no arquivo `agenda.json` dessa pasta.
